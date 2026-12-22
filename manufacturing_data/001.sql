BEGIN IMMEDIATE;
CREATE TABLE source(
 project TEXT NOT NULL, id TEXT NOT NULL, family TEXT NOT NULL, domain TEXT NOT NULL,
 publisher TEXT NOT NULL, region TEXT NOT NULL, language TEXT NOT NULL, url TEXT NOT NULL,
 version TEXT NOT NULL, locator TEXT NOT NULL, collected TEXT NOT NULL, rights TEXT NOT NULL CHECK(json_valid(rights)),
 kind TEXT NOT NULL, applicability TEXT NOT NULL, unit TEXT NOT NULL, hash_scope TEXT NOT NULL,
 sha256 TEXT NOT NULL CHECK(length(sha256)=64), revision TEXT NOT NULL, state TEXT NOT NULL
 CHECK(state IN ('index','pending','reviewed','limited','withdrawn')), reviewer TEXT, etag TEXT,
 PRIMARY KEY(project,id), UNIQUE(project,url), UNIQUE(project,family), UNIQUE(project,sha256));
CREATE INDEX domains ON source(project,domain,state);
CREATE TABLE evidence(project TEXT,id TEXT,body TEXT NOT NULL, PRIMARY KEY(project,id),
 FOREIGN KEY(project,id) REFERENCES source ON DELETE CASCADE);
CREATE TABLE object(project TEXT, library TEXT CHECK(library IN
 ('DFM','SMT','NPI','stencil','github','part','quality','machine','case')), oid TEXT,
 id TEXT NOT NULL, payload TEXT NOT NULL CHECK(json_valid(payload)), PRIMARY KEY(project,library,oid),
 FOREIGN KEY(project,id) REFERENCES source ON DELETE CASCADE);
CREATE INDEX by_source ON object(project,id);
CREATE TABLE relation(project TEXT,library TEXT,oid TEXT,related_lib TEXT,related_id TEXT,
 PRIMARY KEY(project,library,oid,related_lib,related_id),
 FOREIGN KEY(project,library,oid) REFERENCES object ON DELETE CASCADE,
 FOREIGN KEY(project,related_lib,related_id) REFERENCES object ON DELETE CASCADE);
CREATE TABLE candidate(project TEXT,id TEXT,cid TEXT, payload TEXT NOT NULL CHECK(json_valid(payload)),
 reviewer TEXT, bound TEXT, PRIMARY KEY(project,id,cid),
 FOREIGN KEY(project,id) REFERENCES evidence ON DELETE CASCADE);
CREATE TABLE label(project TEXT,id TEXT,qid TEXT, question TEXT NOT NULL, answer TEXT NOT NULL, feedback TEXT NOT NULL,
 split TEXT CHECK(split IN ('train','validation','test')), reviewer TEXT, bound TEXT,
 PRIMARY KEY(project,id,qid), FOREIGN KEY(project,id) REFERENCES evidence ON DELETE CASCADE);
CREATE TABLE event(seq INTEGER PRIMARY KEY, project TEXT NOT NULL, id TEXT NOT NULL, at TEXT NOT NULL,
 action TEXT NOT NULL, previous TEXT, current TEXT);
CREATE INDEX history ON event(project,id,seq);
CREATE TABLE checkpoint(project TEXT, batch TEXT, id TEXT, outcome TEXT, at TEXT,
 PRIMARY KEY(project,batch,id));
CREATE TRIGGER invalidate AFTER DELETE ON object BEGIN
 UPDATE object SET payload=json_set(payload,'$.status','needs_review')
 WHERE project=OLD.project AND library='case' AND json_extract(payload,'$.links') IS NOT NULL
 AND EXISTS (SELECT 1 FROM json_each(payload,'$.links') WHERE value=OLD.library||'/'||OLD.oid);
END;
PRAGMA user_version=1;
COMMIT;
