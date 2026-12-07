"""Frozen v4 historical serving. No training or future truth enters inference."""
from pathlib import Path
from collections import OrderedDict
from threading import RLock
import hashlib
import json
import joblib
import numpy as np
import pandas as pd
from ml.advanced.core import HISTORY
from operations.contract import contract
from weather_context import context as weather_context

TZ = 'America/New_York'
STEP = pd.Timedelta(minutes=15)

class InputError(ValueError):
    pass

def timestamp(value):
    try:
        t = pd.Timestamp(value)
        if pd.isna(t):
            raise ValueError('Missing timestamp')
        t = t.tz_localize(TZ, ambiguous='raise', nonexistent='raise') if t.tzinfo is None else t.tz_convert(TZ)
        if t.minute % 15 or t.second or t.microsecond or t.nanosecond:
            raise ValueError('Not a quarter-hour')
        return t
    except Exception as e:
        raise InputError('Use an unambiguous New York timestamp aligned to 15 minutes.') from e

class Store:
    def __init__(self, folder):
        self.folder = Path(folder)
        manifest = json.loads((self.folder/'manifest.json').read_text())
        for name, digest in manifest['sha256'].items():
            if hashlib.sha256((self.folder/name).read_bytes()).hexdigest() != digest:
                raise RuntimeError('Runtime bundle checksum mismatch')
        self.release_contract = contract(manifest)
        self.baseline_checksums = manifest['sha256']
        self.bundle = joblib.load(self.folder/'candidate_v4.joblib')
        self.model = self.bundle['model']
        self.schema = json.loads((self.folder/'feature_schema.json').read_text())
        if list(self.model.base.feature_name_) != self.schema['feature_columns']:
            raise RuntimeError('Fitted feature schema mismatch')
        frame = pd.read_parquet(self.folder/'inference_observations.parquet')
        frame['datetime'] = pd.to_datetime(frame.datetime).dt.tz_convert(TZ)
        if frame.duplicated(['datetime','region']).any():
            raise RuntimeError('Duplicate observation keys')
        self.wide = frame.pivot(index='datetime', columns='region', values='total_pickups').sort_index()
        self.wide = self.wide.reindex(columns=range(30))
        if self.wide.isna().any().any() or not np.isfinite(self.wide.to_numpy()).all() or (self.wide < 0).any().any():
            raise RuntimeError('Invalid observations')
        expected = pd.date_range(self.wide.index[0], self.wide.index[-1], freq=STEP)
        if not self.wide.index.equals(expected):
            raise RuntimeError('Observation time grid is incomplete')
        self.cutoff = timestamp(self.bundle['training_end'])
        self.minimum = max(self.cutoff, self.wide.index[0] + HISTORY*STEP)
        self.maximum = self.wide.index[-1] + STEP
        self.default = min(self.maximum-48*STEP, self.minimum+(self.maximum-self.minimum)/2).floor('15min')
        self.geo = json.loads((self.folder/'geography.json').read_text())
        self.evaluation = json.loads((self.folder/'final_test_results.json').read_text())
        weather_folder = self.folder.parent/'weather_bundle'
        weather_manifest = json.loads((weather_folder/'manifest.json').read_text())
        for name, digest in weather_manifest['sha256'].items():
            if hashlib.sha256((weather_folder/name).read_bytes()).hexdigest() != digest:
                raise RuntimeError('Weather bundle checksum mismatch')
        self.weather_checksums = weather_manifest['sha256']
        self.weather_bundle = joblib.load(weather_folder/'candidate_weather.joblib')
        self.weather_model = self.weather_bundle['model']
        self.weather_schema = json.loads((weather_folder/'feature_schema.json').read_text())
        if self.weather_model.base.feature_name_ != self.weather_schema['feature_columns']:
            raise RuntimeError('Weather fitted feature schema mismatch')
        self.weather_data = pd.read_parquet(weather_folder/'weather_hourly.parquet')
        self.weather_metrics = json.loads((weather_folder/'june_diagnostics.json').read_text())
        self.weather_selection = json.loads((weather_folder/'selection.json').read_text())
        self.region_labels = json.loads((self.folder.parent/'data/region_labels.json').read_text(encoding='utf-8'))['labels']
        points = np.asarray(self.geo['centers'])*self.geo['scale']+self.geo['mean']
        if len(self.region_labels) != 30 or any(item['id'] != i or not np.allclose([item['lon'],item['lat']],points[i],rtol=0,atol=1e-12) for i,item in enumerate(self.region_labels)):
            raise RuntimeError('Area labels do not match the frozen centroid mapping')
        self.cache = OrderedDict()
        self.lock = RLock()
        self.executions = 0

    def coverage(self):
        return dict(mode='historical', timezone=TZ, step_minutes=15, region_count=30,
                    observed_start=self.wide.index[0].isoformat(), observed_end=self.wide.index[-1].isoformat(),
                    origin_min=self.minimum.isoformat(), origin_max=self.maximum.isoformat(),
                    full_12h_actuals_origin_max=(self.maximum-48*STEP).isoformat(),
                    default_origin=self.default.isoformat(), training_cutoff=self.cutoff.isoformat(),
                    history_steps=HISTORY, max_horizon=48, retained_trip_count=int(self.wide.to_numpy().sum()), observed_rows=int(self.wide.size), weather_used=False, weather_available=True, model_variants=["baseline","weather"], default_variant="baseline", prediction_intervals_available=False)

    def origin(self, value):
        t = timestamp(value)
        if not self.minimum <= t <= self.maximum:
            raise InputError(f'Historical origin must be between {self.minimum.isoformat()} and {self.maximum.isoformat()}.')
        return t

    def forecast(self, value, horizon=48, model_variant="baseline"):
        t = self.origin(value)
        if not isinstance(horizon,int) or isinstance(horizon,bool) or not 1 <= horizon <= 48:
            raise InputError('Horizon must be 1–48 quarter-hour steps.')
        if model_variant not in ['baseline','weather']:
            raise InputError('Choose baseline or weather model variant.')
        with self.lock:
            key = (model_variant,t.isoformat())
            if key not in self.cache:
                # Only rows strictly before t are ever passed to the frozen model.
                history = self.wide.loc[(self.wide.index >= t-HISTORY*STEP) & (self.wide.index < t)]
                if len(history) != HISTORY:
                    raise InputError('Complete 16-day context is unavailable.')
                result = self.forecast_context(history.to_numpy(), t, 48, model_variant)
                self.executions += 1
                self.cache[key] = result
                if len(self.cache) > 32:
                    self.cache.popitem(last=False)
            self.cache.move_to_end(key)
            return t, self.cache[key][:horizon].copy()

    def forecast_context(self, history, origin, horizon, model_variant="baseline"):
        values = np.asarray(history, dtype=np.float32)
        if values.shape != (HISTORY, 30) or not np.isfinite(values).all() or (values < 0).any():
            raise InputError("Complete valid 16-day context is required.")
        model = self.weather_model if model_variant == "weather" else self.model
        times = pd.date_range(origin-HISTORY*STEP, periods=HISTORY+horizon, freq=STEP)
        with self.lock:
            result = np.asarray(model.forecast(values, times, np.array([HISTORY]), horizon))[0]
        if result.shape != (horizon, 30) or not np.isfinite(result).all() or (result < 0).any():
            raise RuntimeError("Invalid model output.")
        return result

    def provenance(self, model_variant):
        weather = model_variant == "weather"
        bundle = self.weather_bundle if weather else self.bundle
        hashes = self.weather_checksums if weather else self.baseline_checksums
        return dict(
            model_id=bundle["candidate_id"],
            artifact_sha256=hashes["candidate_weather.joblib" if weather else "candidate_v4.joblib"],
            feature_schema_sha256=hashes["feature_schema.json"],
            observation_panel_sha256=self.baseline_checksums["inference_observations.parquet"],
            geography_sha256=self.release_contract["geography_sha256"],
            training_cutoff=self.cutoff.isoformat(),
            weather_sha256=hashes.get("weather_hourly.parquet"),
        )

    def regions(self):
        points = np.asarray(self.geo['centers'])*np.asarray(self.geo['scale'])+np.asarray(self.geo['mean'])
        return [dict(id=i, name=self.region_labels[i]['name'], borough=self.region_labels[i]['borough'], lon=float(p[0]), lat=float(p[1]),
                     nta_code=self.region_labels[i]['nta_code'], label_kind=self.region_labels[i]['label_kind'],
                     label_source='NYC Department of City Planning 2020 Neighborhood Tabulation Areas',
                     coordinate_source='inverse StandardScaler transform of fitted K-means centers', boundaries_available=False)
                for i,p in enumerate(points)]

    def predict(self, region, value, horizon, model_variant="baseline"):
        t, predictions = self.forecast(value,horizon,model_variant)
        rows = [dict(datetime=(t+k*STEP).isoformat(), prediction=round(float(v),2)) for k,v in enumerate(predictions[:,region])]
        past = self.wide.loc[self.wide.index<t,region].tail(192)
        last = self.wide.loc[self.wide.index<t].iloc[-1]
        return dict(region=region, origin=t.isoformat(), forecast=rows,
                    history=[dict(datetime=d.isoformat(),actual=float(v)) for d,v in past.items()],
                    heatmap=[dict(region=int(r),activity=float(v)) for r,v in last.items()],
                    heatmap_datetime=(t-STEP).isoformat(), heatmap_kind='observed',
                    weather=weather_context(self.weather_data,t,model_variant=="weather"), feature_importance=None, alerts=[], demo=False,
                    metadata=dict(candidate_id=(self.weather_bundle if model_variant=='weather' else self.bundle)['candidate_id'], model_variant=model_variant, timezone=TZ, mode='historical',
                                  weather_used=model_variant=='weather', prediction_intervals_available=False, operational_alerts_available=False,
                                  provenance=self.provenance(model_variant)))

    def info(self):
        return dict(candidate_id=self.bundle['candidate_id'], architecture='XGBoost + recursive calendar feedback',
                    feature_count=len(self.schema['feature_columns']), feature_columns=self.schema['feature_columns'],
                    training_cutoff=self.cutoff.isoformat(), timezone=TZ, max_horizon=48, step_minutes=15,
                    target='Retained completed NYC Yellow Taxi trips per region per 15-minute bin',
                    limitations=['Historical 2016 benchmark; not a current live service.',
                                 'Post-trip fare, distance and geographic filters; zero-latency observation availability is an idealization.',
                                 'V4 excludes weather. Optional weather mode uses lagged retrospective ERA5 reanalysis and reused diagnostic windows; not a fresh holdout.',
                                 'No calibrated prediction bands, operational alerts or validated whole-model attribution.'],
                    weather_used=False, weather_available=True, prediction_intervals_available=False, feature_importance=None,
                    variants={'weather':dict(candidate_id=self.weather_bundle['candidate_id'],architecture='XGBoost + calendar feedback + lagged ERA5 weather',feature_count=len(self.weather_schema['feature_columns']),feature_columns=self.weather_schema['feature_columns'],training_cutoff=self.cutoff.isoformat(),weather_used=True,experimental=True,selection=self.weather_selection)})

    def metrics(self):
        return dict(period='June 2016', origins=55, points=79200, horizon_steps=48,
                    selected=self.evaluation['windows']['june_primary']['records']['calendar_feedback'],
                    variants={'weather':self.weather_metrics['records']['weather']},weather_evaluation_note='June is reused diagnostic evidence for weather mode; no independent fresh test.',
                    interpretation='WAPE is error, not accuracy. Cumulative 48-step WAPE differs from the individual lead-48 error. Bootstrap metric CI is not a prediction band.')

    def historical(self, region, start=None, end=None):
        data = self.wide[region]
        if start is not None: data = data.loc[data.index >= timestamp(start)]
        if end is not None: data = data.loc[data.index < timestamp(end)]
        if len(data)>4096: raise InputError('Request at most 4096 observation bins.')
        return dict(region=region, timezone=TZ, source='observed retained Yellow Taxi trips',
                    history=[dict(datetime=d.isoformat(),actual=float(v)) for d,v in data.items()])

    def insights(self, value):
        t = self.origin(value)
        history = self.wide.loc[self.wide.index<t].tail(HISTORY)
        totals = history.sum(axis=1)
        return dict(origin=t.isoformat(), window_start=history.index[0].isoformat(), window_end=history.index[-1].isoformat(),
                    source='observations strictly before origin',
                    hourly=[dict(hour=int(k),mean=float(v)) for k,v in totals.groupby(totals.index.hour).mean().items()],
                    regional=[dict(region=int(k),total=float(v)) for k,v in history.sum().items()])
