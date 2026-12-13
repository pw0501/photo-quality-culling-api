"""Same-run recovery: immutable analysis batches and a fail-closed publish cursor."""
import asyncio
import hashlib
import json
import time

from .memory import resident_mib, limit_mib, trim

BATCH = 10
PUBLISH_SIZE = 25


class ProgressError(RuntimeError):
    pass


class Progress:
    def __init__(self, actor, sources, data):
        self.actor = actor
        identity = [data, [(s.url, s.sku, s.variant, s.upload) for s in sources]]
        fingerprint = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
        self.state = dict(version='1.6.1', fingerprint=fingerprint, batches=0, saved=0,
                          published=0, charged=0, phase='analysis', pending=None)
        self.cleanup_enabled = data.get('cleanupCheckpoints', True)
        self.buffer = []
        self.saved = []
        self.index = 0
        self.start = time.monotonic()
        self.reused = 0

    async def load(self):
        previous = await self.actor.get_value('PROGRESS')
        if previous is None:
            return
        if not isinstance(previous, dict) or not previous:
            raise ProgressError('Invalid run checkpoint. Inspect Dataset and payment records.')
        if any(previous.get(k) != self.state[k] for k in ('fingerprint', 'version')):
            raise ProgressError('Inputs changed since checkpoint. Start a separate run.')
        if previous.get('pending') is not None:
            raise ProgressError('Unconfirmed Dataset write or charge. Inspect receipts before retrying.')
        if (previous.get('phase') not in ('analysis', 'publish', 'complete', 'failed')
                or any(type(previous.get(k)) is not int or not 0 <= previous[k] <= 1000
                       for k in ('published', 'charged', 'saved', 'batches'))
                or not previous['charged'] <= previous['published'] <= previous['saved']
                or (previous['phase'] == 'analysis' and previous['published'])
                or previous['batches'] != (previous['saved'] + BATCH - 1) // BATCH):
            raise ProgressError('Inconsistent run checkpoint. Inspect Dataset and payment records.')
        self.state = previous
        if self.state['phase'] in ('complete', 'failed'):
            return
        for number in range(self.state['batches']):
            batch = await self.actor.get_value(f'ANALYSIS-{number:04}')
            if not batch:
                raise ProgressError('Missing analysis checkpoint.')
            self.saved.extend(batch)
        if len(self.saved) != self.state['saved']:
            raise ProgressError('Incomplete analysis checkpoint.')
        self.reused = len(self.saved)

    async def cleanup(self):
        # The terminal marker must be durable before removing any recovery data.
        # Repeating cleanup after interruption is safe and never replays publication.
        if not self.cleanup_enabled or self.state.get('cleaned'):
            return
        if self.state['phase'] not in ('complete', 'failed'):
            raise ProgressError('Cannot clean up an unfinished run.')
        try:
            store = await self.actor.open_key_value_store()
            for number in range(self.state['batches']):
                key = f'ANALYSIS-{number:04}'
                await store.delete_value(key)
                if await store.record_exists(key):
                    raise ProgressError('Checkpoint still present.')
            self.state['cleaned'] = True
            await self.persist()
        except Exception:
            raise ProgressError('Results committed. Cleanup incomplete. Resume this run only.') from None

    def replay(self, label, digest):
        if self.index >= len(self.saved):
            return None
        entry = self.saved[self.index]
        if entry['row']['url'] != label or entry['digest'] != digest:
            raise ProgressError('Source changed since checkpoint. Check the original file.')
        self.index += 1
        return entry

    async def record(self, row, preview, digest, remaining=None):
        self.buffer.append(dict(row=row, preview=preview, digest=digest))
        self.index += 1
        if len(self.buffer) >= BATCH:
            await self.flush(remaining)

    async def flush(self, remaining=None):
        if not self.buffer:
            return
        try:
            await self.actor.set_value(f"ANALYSIS-{self.state['batches']:04}", self.buffer)
            self.state['batches'] += 1
            self.state['saved'] += len(self.buffer)
            self.buffer = []
            await asyncio.to_thread(trim)
            elapsed = time.monotonic() - self.start
            estimate = None if remaining is None else round(elapsed * remaining / max(1, self.index - self.reused))
            self.state.update(rssMiB=resident_mib(), limitMiB=limit_mib(),
                              archiveRemaining=remaining, archiveEtaSeconds=estimate)
            await self.persist()
            self.actor.log.info('Saved %d rows, RSS %d MiB, archive ETA (s) %s',
                                self.index, self.state['rssMiB'], estimate)
        except Exception as exc:
            raise ProgressError('Failed to persist analysis checkpoint.') from exc

    async def persist(self):
        await self.actor.set_value('PROGRESS', dict(self.state))

    async def ready(self, skipped, pending):
        if self.index < len(self.saved):
            raise ProgressError('Source shortened since checkpoint.')
        await self.flush(0)
        self.state.update(phase='publish', skipped=skipped, unprocessed=pending)
        await self.persist()

    async def publish(self, rows, charge, event, offset=0):
        # A stopped process cannot know whether an in-flight SDK call succeeded.
        # Persist intent first. Never replay a write with an ambiguous receipt.
        for start in range(max(0, self.state['published'] - offset), len(rows), PUBLISH_SIZE):
            batch = rows[start:start + PUBLISH_SIZE]
            if charge:
                manager = self.actor.get_charging_manager()
                pricing = manager.get_pricing_info()
                available = manager.calculate_max_event_charge_count_within_limit(event)
                if (not pricing.is_pay_per_event or str(pricing.per_event_prices.get(event)) != self.state['rate']
                        or pricing.per_event_prices.get('apify-default-dataset-item', 0) > 0
                        or (available is not None and available < len(batch))):
                    raise ProgressError('Pricing or available budget changed. Publishing paused.')
            self.state['pending'] = dict(offset=offset + start, count=len(batch), paid=charge)
            await self.persist()
            if charge:
                receipt = await self.actor.push_data(batch, charged_event_name=event)
                if (type(getattr(receipt, 'charged_count', None)) is not int
                        or receipt.charged_count != len(batch)):
                    raise ProgressError('Partial charge. Check receipts before retrying.')
                self.state['charged'] += len(batch)
            else:
                await self.actor.push_data(batch)
            self.state.update(published=offset + start + len(batch), pending=None)
            await self.persist()
