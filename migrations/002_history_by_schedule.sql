CREATE INDEX deliveries_history_by_schedule
ON deliveries (scheduled_at DESC, id DESC);
