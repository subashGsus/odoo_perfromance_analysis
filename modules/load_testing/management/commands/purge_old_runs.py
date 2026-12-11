"""Delete old Locust run directories (raw JSONL events + logs).

DB aggregates/results are kept; only the bulky raw event files are purged
(retention from RAW_EVENT_RETENTION_DAYS, default 7).
"""
import shutil
import time
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Purge Locust run directories older than the retention window."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=None,
                            help="Retention days (default: settings RAW_EVENT_RETENTION_DAYS).")
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        days = options["days"] if options["days"] is not None else settings.PLATFORM_LIMITS["raw_event_retention_days"]
        root = Path(settings.BASE_DIR) / "media" / "locust_runs"
        if not root.exists():
            self.stdout.write("No run directories.")
            return
        cutoff = time.time() - days * 86400
        removed = kept = 0
        for run_dir in sorted(root.iterdir()):
            if not run_dir.is_dir():
                continue
            if run_dir.stat().st_mtime < cutoff:
                if options["dry_run"]:
                    self.stdout.write(f"[dry-run] would delete {run_dir}")
                else:
                    shutil.rmtree(run_dir, ignore_errors=True)
                    self.stdout.write(f"deleted {run_dir}")
                removed += 1
            else:
                kept += 1
        self.stdout.write(self.style.SUCCESS(f"purge_old_runs days={days}: removed={removed} kept={kept}"))
