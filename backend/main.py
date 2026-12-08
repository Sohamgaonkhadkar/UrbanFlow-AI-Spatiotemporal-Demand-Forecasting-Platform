import json
import os
import logging
from pathlib import Path
from contextlib import asynccontextmanager
from typing import Annotated, Literal
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from service import Store, InputError
from modern.api import router as modern_router
from operations.replay import forecast_result, issue, replay_history
from operations.reporting import operations_report

log = logging.getLogger('urbanflow')
@asynccontextmanager
async def lifespan(app, *, hosted=False):
    app.state.store = Store(Path(os.getenv('URBANFLOW_BUNDLE', Path(__file__).resolve().parent/'bundle')))
    ledger = None if hosted else os.getenv("URBANFLOW_REPLAY_DB")
    app.state.ledger = Path(ledger).resolve() if ledger else None
    app.state.replay_snapshot = None
    if hosted:
        snapshot = Path(__file__).resolve().parent / "data" / "replay_demo.json"
        app.state.replay_snapshot = json.loads(snapshot.read_text(encoding="utf-8"))
    yield

app = FastAPI(title='UrbanFlow AI historical forecasting', version='4.0.0', lifespan=lifespan)
app.include_router(modern_router)
app.add_middleware(CORSMiddleware, allow_origins=os.getenv('CORS_ORIGINS','http://localhost:5173,http://127.0.0.1:5173,http://127.0.0.1:4175').split(','), allow_methods=['GET','POST'], allow_headers=['Content-Type'])

@app.exception_handler(InputError)
async def invalid(request, exc):
    return JSONResponse(status_code=422, content={'detail':str(exc)})

@app.exception_handler(Exception)
async def failure(request, exc):
    log.exception('Request failed')
    return JSONResponse(status_code=500, content={'detail':'Forecast service failed. No fallback values were generated.'})

Region = Annotated[int, Query(ge=0,le=29)]
ForecastId = Annotated[str, Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_.-]+$")]


class BatchRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    datetime: str
    horizon: int = Field(default=48,ge=1,le=48,strict=True)
    mode: Literal['historical', 'historical_replay'] = 'historical'
    model_variant: Literal['baseline','weather'] = 'baseline'
    forecast_id: ForecastId | None = None


class ForecastRequest(BatchRequest):
    region: int = Field(ge=0,le=29,strict=True)


def rows(times, values):
    return [dict(datetime=stamp, prediction=round(float(value), 2)) for stamp, value in zip(times, values)]


def ordinary_replay(body, request):
    if body.mode == 'historical':
        if body.forecast_id is not None:
            raise InputError('A forecast ID requires historical_replay mode.')
        return None
    if body.forecast_id is None or body.model_variant != 'baseline':
        raise InputError('Replay requires a forecast ID and uses the active registry model without weather.')
    path, store = writable_replay(request)
    return issue(path, store, body.forecast_id, body.datetime, body.horizon)

@app.get('/health')
def health(request: Request):
    return {'status':'ok','model_loaded':True,'mode':'historical','candidate_id':request.app.state.store.bundle['candidate_id']}

@app.get('/coverage')
def coverage(request: Request): return request.app.state.store.coverage()

@app.get('/regions')
def regions(request: Request): return request.app.state.store.regions()

@app.get('/model/info')
def info(request: Request): return request.app.state.store.info()

@app.get('/model/metrics')
def metrics(request: Request): return request.app.state.store.metrics()

@app.post('/predict')
def predict(body: ForecastRequest, request: Request):
    if replay := ordinary_replay(body, request):
        history, heatmap = replay_history(request.app.state.ledger, replay, body.region)
        provenance = replay['provenance']
        return dict(region=body.region, origin=replay['origin'], forecast_id=replay['forecast_id'],
                    issued_at=replay['issued_at'], scope=replay['scope'],
                    forecast=rows(replay['events'], [step[body.region] for step in replay['predictions']]),
                    history=history, heatmap=heatmap, heatmap_datetime=provenance['history_event_end'],
                    heatmap_kind='observed', weather=None, feature_importance=None, alerts=[], demo=False,
                    metadata=dict(candidate_id=provenance['model_id'], model_variant='registry',
                                  mode=replay['mode'], timezone='America/New_York', weather_used=False,
                                  prediction_intervals_available=False, operational_alerts_available=False,
                                  provenance=provenance))
    return request.app.state.store.predict(body.region,body.datetime,body.horizon,body.model_variant)

@app.post('/predict/batch')
def batch(body: BatchRequest, request: Request):
    if replay := ordinary_replay(body, request):
        return dict(origin=replay['origin'], timezone='America/New_York', mode=replay['mode'],
                    scope=replay['scope'], forecast_id=replay['forecast_id'], issued_at=replay['issued_at'],
                    provenance=replay['provenance'], forecasts=[
                        dict(region=region, forecast=rows(replay['events'], values))
                        for region, values in enumerate(zip(*replay['predictions']))])
    store=request.app.state.store
    t,p=store.forecast(body.datetime,body.horizon,body.model_variant)
    return {'origin':t.isoformat(),'timezone':'America/New_York','provenance':store.provenance(body.model_variant),'forecasts':[
        {'region':r,'forecast':[{'datetime':(t+k*__import__('pandas').Timedelta(minutes=15)).isoformat(),'prediction':round(float(v),2)} for k,v in enumerate(p[:,r])]}
        for r in range(30)]}

@app.get('/historical')
def historical(request: Request,region: Region,start: str,end: str):
    return request.app.state.store.historical(region,start,end)

@app.get('/insights')
def insights(request: Request,datetime: str): return request.app.state.store.insights(datetime)

@app.get('/activity')
def activity(request: Request,datetime: str,mode: Literal['observed','forecast']='observed',model_variant: Literal['baseline','weather']='baseline'):
    s=request.app.state.store;t=s.origin(datetime)
    if mode=='forecast':
        t,p=s.forecast(datetime,1,model_variant);values=p[0];stamp=t
    else:
        values=s.wide.loc[s.wide.index<t].iloc[-1].to_numpy();stamp=t-__import__('pandas').Timedelta(minutes=15)
    return {'datetime':stamp.isoformat(),'kind':mode,'units':'retained trips per 15 minutes','activity':[{'region':r,'activity':round(float(v),2)} for r,v in enumerate(values)]}

@app.get('/weather')
def weather(request: Request,datetime: str,model_variant: Literal['baseline','weather']='baseline'):
    from weather_context import context
    store=request.app.state.store
    return context(store.weather_data,store.origin(datetime),model_variant=='weather')

class ReplayRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    forecast_id: ForecastId
    origin: str
    horizon: int = Field(default=48, ge=1, le=48, strict=True)


def replay_state(request):
    path = request.app.state.ledger
    if path is None or not path.is_file():
        raise HTTPException(404, "Historical replay ledger is not configured.")
    return path, request.app.state.store


def writable_replay(request):
    if request.app.state.replay_snapshot is not None:
        raise HTTPException(405, "The hosted replay demo is read-only.", headers={"Allow": "GET"})
    return replay_state(request)


@app.get("/operations")
def operations(request: Request):
    if request.app.state.replay_snapshot is not None:
        return request.app.state.replay_snapshot
    path, store = replay_state(request)
    return operations_report(path, store)


@app.post("/operations/forecasts")
def replay_forecast(body: ReplayRequest, request: Request):
    path, store = writable_replay(request)
    return issue(path, store, body.forecast_id, body.origin, body.horizon)


@app.get("/operations/forecasts/{forecast_id}")
def replay_forecast_result(forecast_id: str, request: Request):
    path, store = replay_state(request)
    result = forecast_result(path, store.release_contract, forecast_id)
    if result is None:
        raise HTTPException(404, "Forecast ID is not in the historical replay ledger.")
    return result
