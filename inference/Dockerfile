FROM public.ecr.aws/lambda/python:3.12@sha256:3296e089e49e9bee1c5754fddf5ea04258273257aabb1b5ba0ea3d44834263f7

COPY backend/requirements.lock ${LAMBDA_TASK_ROOT}/backend/requirements.lock
RUN pip install --no-cache-dir --require-hashes -r ${LAMBDA_TASK_ROOT}/backend/requirements.lock
COPY backend ${LAMBDA_TASK_ROOT}/backend
COPY model_pipeline ${LAMBDA_TASK_ROOT}/model_pipeline
COPY inference/app.py ${LAMBDA_TASK_ROOT}/inference/app.py

CMD ["inference.app.handler"]
