import time
from django.core.management.base import BaseCommand
from django.db import close_old_connections
from chat.scheduled import deliver_due_messages


class Command(BaseCommand):
    help = "Deliver scheduled messages; keep this worker running alongside the web server."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Process due messages once and exit.")
        parser.add_argument("--interval", type=int, default=10, help="Seconds between checks (default 10).")

    def handle(self, *args, **options):
        if options["interval"] < 1:
            raise ValueError("Interval must be at least one second.")
        while True:
            close_old_connections()
            try:
                count = deliver_due_messages()
                if count:
                    self.stdout.write(f"Delivered {count} scheduled message(s).")
            except Exception as error:
                self.stderr.write(f"Scheduled message delivery failed: {error}")
                if options["once"]:
                    raise
            if options["once"]:
                return
            time.sleep(options["interval"])
