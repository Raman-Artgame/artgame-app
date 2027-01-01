-- HEAD 07.12 «зачем мне столько сообщений»: возвраты публикаций автору — пачкой, одним сообщением (mktnotify.flush_returns).
CREATE TABLE IF NOT EXISTS mkt_ret_queue (
  id bigserial PRIMARY KEY,
  tg_id bigint NOT NULL,
  line text NOT NULL,
  at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS mkt_ret_queue_tg ON mkt_ret_queue (tg_id);
