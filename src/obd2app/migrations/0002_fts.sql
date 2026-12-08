CREATE VIRTUAL TABLE manual_fts USING fts5(
  heading, text, dtc_codes,
  content='manual_chunks', content_rowid='id',
  tokenize='porter unicode61 remove_diacritics 2'
);

CREATE TRIGGER manual_chunks_ai AFTER INSERT ON manual_chunks BEGIN
  INSERT INTO manual_fts(rowid, heading, text, dtc_codes)
  VALUES (new.id, new.heading, new.text, new.dtc_codes);
END;

CREATE TRIGGER manual_chunks_ad AFTER DELETE ON manual_chunks BEGIN
  INSERT INTO manual_fts(manual_fts, rowid, heading, text, dtc_codes)
  VALUES ('delete', old.id, old.heading, old.text, old.dtc_codes);
END;

CREATE TRIGGER manual_chunks_au AFTER UPDATE ON manual_chunks BEGIN
  INSERT INTO manual_fts(manual_fts, rowid, heading, text, dtc_codes)
  VALUES ('delete', old.id, old.heading, old.text, old.dtc_codes);
  INSERT INTO manual_fts(rowid, heading, text, dtc_codes)
  VALUES (new.id, new.heading, new.text, new.dtc_codes);
END;
