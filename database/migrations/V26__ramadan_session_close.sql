-- V26: each session's real close time, and the POC news session dates corrected for Ramadan 2022.
--
-- An article counts for the first EGX session it can still affect: the same day if it was published before
-- that session's close, otherwise the next session. Until now every session was assumed to close at 14:30.
-- During Ramadan 1443 (3 to 28 April 2022) the EGX closed at 13:30, so 13 Direct POC articles published
-- between 13:30 and 14:30 were counted for a session that had already ended: a look-ahead. Evaluation Layer
-- v1.9 (G7, effective_date_after_close) holds exactly these 13 for review.
--
-- Source of the hours: the Evaluation Layer calendar research (config/nlp/evaluation_layer.yaml,
-- trading_calendar.session_hours): regular session 10:00-14:30, Ramadan 1443 10:00-13:30, both verified for
-- the POC year. Other Ramadan periods are not verified yet, so they keep the regular close here.
--
-- v_article_effective_date (R__views.sql) uses the new column, so every view built on it follows.

ALTER TABLE trading_calendar ADD COLUMN session_close_local TIME;

COMMENT ON COLUMN trading_calendar.session_close_local IS
    'Close of this session, Africa/Cairo local time. NULL = the regular 14:30 close.';

UPDATE trading_calendar
SET session_close_local = TIME '13:30'
WHERE trade_date BETWEEN DATE '2022-04-03' AND DATE '2022-04-28';

-- direct_poc_article_news keeps the dates it was built with (V22), so correct them with the same rule as the view.
UPDATE direct_poc_article_news d
SET effective_trade_date = fixed.new_date
FROM (
    SELECT a.article_id,
           (SELECT min(c.trade_date)
              FROM trading_calendar c
             WHERE c.trade_date > (a.published_at AT TIME ZONE 'Africa/Cairo')::date
                OR (c.trade_date = (a.published_at AT TIME ZONE 'Africa/Cairo')::date
                    AND (a.published_at AT TIME ZONE 'Africa/Cairo')::time
                        < coalesce(c.session_close_local, TIME '14:30'))
           ) AS new_date
    FROM direct_poc_article_news a
) AS fixed
WHERE d.article_id = fixed.article_id
  AND fixed.new_date IS NOT NULL
  AND d.effective_trade_date IS DISTINCT FROM fixed.new_date;
