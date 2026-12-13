"""Export the public read API without starting the application or its scheduler."""
import json
from pathlib import Path
from fastapi.openapi.utils import get_openapi
from app.routers.public_linear import router
from fastapi import FastAPI


def schema():
    app = FastAPI()
    app.include_router(router, prefix='/api')
    return get_openapi(title='Aivenir public linear cases', version='1', routes=app.routes)


if __name__ == '__main__':
    target = Path(__file__).resolve().parents[2] / 'DOCS/development/public-linear.openapi.json'
    target.write_text(json.dumps(schema(), ensure_ascii=False, indent=2)+'\n')
    print(target)
