from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from .models import (
    DeliveryReceipt,
    GenerationTask,
)


@dataclass
class DeliveryReceipts:
    lookup: Callable[[str], GenerationTask | None]
    persist: Callable[[GenerationTask], None]

    def claim_delivery(self, record, paths):
        """Single event loop, no await between testing and claiming."""
        if self.lookup(record.task_id) is not record:
            return []
        allowed = record.runtime.approved if record.is_active else record.result_paths
        claimed = [
            p
            for p in dict.fromkeys(paths)
            if p in allowed
            and p not in record.runtime.in_flight
            and p not in record.sending_paths
            and p not in record.delivered_paths
        ]
        if claimed:
            previous = list(record.sending_paths)
            record.sending_paths.extend(
                p for p in claimed if p not in record.sending_paths
            )
            record.runtime.in_flight.update(claimed)
            record.delivery_receipts.append(
                DeliveryReceipt(
                    paths=claimed,
                    state="sending",
                    at=datetime.now().isoformat(),
                )
            )
            try:
                self.persist(record)
            except Exception:
                record.sending_paths = previous
                record.runtime.in_flight.difference_update(claimed)
                record.delivery_receipts.pop()
                raise
        return claimed

    def confirm_delivery(self, record, paths, *, sent):
        record.runtime.in_flight.difference_update(paths)
        if sent:
            for path in paths:
                if path in record.sending_paths:
                    record.sending_paths.remove(path)
        for receipt in reversed(record.delivery_receipts):
            if receipt.paths == paths and receipt.state == "sending":
                receipt.state = "sent" if sent else "unknown"
                receipt.at = datetime.now().isoformat()
                break
        if sent:
            self.mark_generation_task_delivered(record.task_id, paths=paths)
        else:
            # Unconfirmed deliveries stay in sending_paths ("unknown") so they
            # are never automatically claimed again.
            self.persist(record)

    def mark_delivery_unknown(self, record, paths):
        """Record an unresolved delivery attempt whose platform outcome is unknown."""
        record.runtime.in_flight.difference_update(paths)
        for receipt in reversed(record.delivery_receipts):
            if receipt.paths == paths and receipt.state == "sending":
                receipt.state = "unknown"
                receipt.at = datetime.now().isoformat()
                break
        self.persist(record)

    def mark_failure_notification(
        self,
        task_id: str,
        *,
        sent: bool,
    ) -> GenerationTask | None:
        """Record failure notification outcome separately from image delivery."""
        record = self.lookup(task_id)
        if not record:
            return None
        record.failure_notification_sent = bool(sent)
        record.failure_notification_status = "sent" if sent else "unknown"
        self.persist(record)
        return record

    def mark_generation_task_delivered(
        self,
        task_id: str,
        *,
        paths: list[str] | None = None,
    ) -> GenerationTask | None:
        """Record that a finished task result has reached the user.

        Args:
            task_id: Generation task ID whose result was delivered.
            paths: Image paths delivered to the user. Defaults to the task result
                paths so successful tasks keep a delivery trail.

        Returns:
            The updated record, or ``None`` when the task is unknown.

        """
        record = self.lookup(task_id)
        if not record:
            return None
        record.delivered = True
        record.delivered_at = record.delivered_at or datetime.now()
        delivered_paths = record.result_paths if paths is None else paths
        for path in delivered_paths:
            if path not in record.delivered_paths:
                record.delivered_paths.append(path)
        self.persist(record)
        return record
