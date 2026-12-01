# mro-ai HDI container

HDI design-time table definitions for the `mro-ai` schema, deployed into a
Cloud Foundry `hana`/`hdi-shared` HDI container (as opposed to
`schema_record_photos.sql` at the repo root, which is the equivalent DDL
for a plain, non-HDI HANA schema). This is what currently backs the live
`mro-ai-db` container (host/schema in `.env`, not committed).

## What's here

```
src/
  .hdiconfig                          declares which plugin builds each file suffix - required
  users.hdbtable
  manuals.hdbtable
  manual_chunks.hdbtable              REAL_VECTOR(768) - see backend/config.py EMBEDDING_DIM
  maintenance_records.hdbtable
  conversations.hdbtable
  record_photos.hdbtable              optional - mirrors schema_record_photos.sql
  idx_*.hdbindex                      supporting indexes
verify_schema.py                      reads default-env.json, connects, lists tables + vector width
```

No foreign keys: the `com.sap.hana.di.table` plugin rejects inline
`FOREIGN KEY` clauses in a `.hdbtable` ("this artifact type must not have
references to other objects") - cross-table FKs need a separate
`.hdbconstraint` file. The app already manages cascades itself (see
`delete_maintenance_record()` in `backend/database.py`), so none were added.

## One-time setup (already done once for this project)

1. The backing SAP HANA Cloud instance must have HDI-container support
   enabled (BTP Cockpit → HANA Cloud Central → the instance → enable
   support for HDI containers). A plain running instance is not enough -
   `cf create-service hana hdi-shared <name>` fails with
   *"There is no database available"* until this is on.
2. Create the container once:
   ```bash
   cf create-service hana hdi-shared mro-ai-db
   ```

## Deploying / redeploying the schema

```bash
cd hdi-db
npm install
cf create-service-key mro-ai-db mro-ai-db-key   # first time only
cf service-key mro-ai-db mro-ai-db-key          # prints the binding JSON
```

Wrap that JSON in `default-env.json` (gitignored - never commit it) in this
shape:

```json
{
  "VCAP_SERVICES": {
    "hana": [
      {
        "label": "hana", "plan": "hdi-shared", "name": "mro-ai-db",
        "tags": ["hana"], "instance_name": "mro-ai-db",
        "credentials": { "...": "...paste the service-key JSON's contents here..." }
      }
    ]
  }
}
```

Then run:

```bash
npm start
```

This builds the container - creating/altering tables to match the
`.hdbtable`/`.hdbindex` files above. Safe to re-run: HDI diffs the
container's current state against these files and only applies the
difference (a run with nothing changed reports "0 modified or added
files" and "No make necessary").

**Known quirk:** the deploy process sometimes doesn't exit on its own even
after printing `Deployment to container ... done` / `Application can be
stopped` - if it hangs there, the work is already finished; just kill the
process rather than waiting on it.

## Verifying

```bash
python verify_schema.py
```

Connects with the runtime (`_RT`) credentials from `default-env.json` and
prints every table plus `MANUAL_CHUNKS.EMBEDDING`'s actual vector width.

## Getting the app's runtime credentials

The same service key's `host`, `port`, `schema`, `user` and `password`
fields are what `mro-ai`'s `.env` needs for `HANA_HOST` / `HANA_PORT` /
`HANA_SCHEMA` / `HANA_USER` / `HANA_PASSWORD` - this is the DML-only
"runtime" user the main README describes (see "Schema Verification" in
`backend/database.py`). The same key also carries `hdi_user`/`hdi_password`
(the deploy-time identity `@sap/hdi-deploy` uses) - the app itself only
ever needs `user`/`password`.
