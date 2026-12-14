from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.template.loader import render_to_string

from ...inventory import SIZE
from ...views import page_data


class Command(BaseCommand):
    help = "Export an offline store with the saved benchmark queries and rankings."

    def add_arguments(self, parser):
        parser.add_argument("output", type=Path)

    def handle(self, *args, **options):
        data = page_data(replay=True)
        if len(data["products"]) != SIZE:
            raise CommandError("Run seed_store first.")
        html = render_to_string("store.html", {"store": data})
        options["output"].write_text(html, encoding="utf-8")
