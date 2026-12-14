"""Local demo only. Never point this project at an application database."""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA = BASE_DIR / ".data" / "100k"
DATA.mkdir(parents=True, exist_ok=True)
SECRET_KEY = "local-disposable-demo-only"
DEBUG = False
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "testserver"]
ROOT_URLCONF = "catalog.urls"
INSTALLED_APPS = ["django.contrib.contenttypes", "django_graph_search", "catalog"]
DEFAULT_AUTO_FIELD = "django.db.models.AutoField"
MIDDLEWARE = ["django.middleware.common.CommonMiddleware"]
TEMPLATES = [{"BACKEND": "django.template.backends.django.DjangoTemplates", "APP_DIRS": True}]
POSTGRES = os.environ.get("STORE_DB", "sqlite") == "postgres"
if POSTGRES:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": "dgs_catalog_demo_100k",
            "USER": os.environ.get("PGUSER", "postgres"),
            "PASSWORD": os.environ.get("PGPASSWORD", ""),
            "HOST": os.environ.get("PGHOST", "localhost"),
            "PORT": os.environ.get("PGPORT", "5432"),
        }
    }
    VECTOR_STORE = {
        "BACKEND": "django_graph_search.backends.PgvectorBackend",
        "OPTIONS": {"table_name": "demo_vectors", "dimension": 384, "distance": "cosine"},
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": DATA / "catalog.sqlite3",
        }
    }
    VECTOR_STORE = {
        "BACKEND": "django_graph_search.backends.FaissBackend",
        "OPTIONS": {"persist_path": str(DATA / "catalog.faiss")},
    }

MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
REVISION = "e8f8c211226b894fcb81acc59f3b34ba3efd5f42"
GRAPH_SEARCH = {
    "MODELS": [
        {
            "model": "catalog.Product",
            "fields": ["name", "sku", "description", "department__name", "tags__name"],
            "follow_relations": False,
        }
    ],
    "AUTO_INDEX": False,
    "DELTA_INDEXING": False,
    "ADMIN_SEARCH_ENABLED": False,
    "VECTOR_STORE": VECTOR_STORE,
    "EMBEDDINGS": {
        "default": {
            "BACKEND": "django_graph_search.embeddings.SentenceTransformerBackend",
            "MODEL_NAME": MODEL,
            "OPTIONS": {"device": "cpu", "revision": REVISION},
        }
    },
}
