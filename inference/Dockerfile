FROM public.ecr.aws/lambda/python:3.12@sha256:3296e089e49e9bee1c5754fddf5ea04258273257aabb1b5ba0ea3d44834263f7

COPY inference/requirements.lock /tmp/requirements.lock
RUN pip install --no-cache-dir --require-hashes --only-binary=:all: -r /tmp/requirements.lock

COPY backend ${LAMBDA_TASK_ROOT}/backend
COPY model_pipeline ${LAMBDA_TASK_ROOT}/model_pipeline
COPY inference/__init__.py inference/app.py ${LAMBDA_TASK_ROOT}/inference/

CMD ["inference.app.handler"]
