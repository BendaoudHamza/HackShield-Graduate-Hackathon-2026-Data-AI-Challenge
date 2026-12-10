import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';

// This PostgreSQL test uses a minimal Supabase metadata shim. It does not run
// the Storage HTTP API, Auth server or Realtime service.
const runtimeDirectory = process.argv[2];
if (!runtimeDirectory) throw new Error('Pass the directory where @electric-sql/pglite is installed.');
const requireRuntime = createRequire(resolve(runtimeDirectory, 'package.json'));
const { PGlite } = requireRuntime('@electric-sql/pglite');
const db = new PGlite();

const owner = '11111111-1111-4111-8111-111111111111';
const other = '22222222-2222-4222-8222-222222222222';
const claim = '33333333-3333-4333-8333-333333333333';
const reserve = '44444444-4444-4444-8444-444444444444';
const estimate = '55555555-5555-4555-8555-555555555555';
const declaration = '66666666-6666-4666-8666-666666666666';
const extra = '77777777-7777-4777-8777-777777777777';
const estimatePath = `${owner}/${claim}/repair_estimate/${estimate}.txt`;
const declarationPath = `${owner}/${claim}/accident_declaration/${declaration}.pdf`;
const extraPath = `${owner}/${claim}/supporting_document/${extra}.json`;
const count = async (sql, params) => Number((await db.query(sql, params)).rows[0].count);
const denied = (action, code) => assert.rejects(action, { code });

async function asUser(userId) {
  await db.exec('reset role; set role authenticated;');
  await db.query("select set_config('request.jwt.claim.sub', $1, false)", [userId]);
}

async function insertDraft(id, reference) {
  return db.query(`insert into public.claims (
     id, claim_id, policy_id, requested_policy_id, incident_date,
     incident_type, incident_description, estimated_amount_eur, reported_by
   ) values ($1, $2, 'POL-SYN-AUTO-001', 'POL-SYN-AUTO-001', '2026-11-17',
     'collision', 'Synthetic parking impact', 1850.00, 'policyholder')`, [id, reference]);
}

async function reserveAttachment(id, path, category, extension, mime) {
  return db.query(`insert into public.attachments (
    id, claim_id, original_filename, storage_path, category, file_extension, detected_mime_type, file_size
  ) values ($1, $2, $3, $4, $5, $6, $7, 124)`, [id, claim, `demo.${extension}`, path, category, extension, mime]);
}

try {
  await db.exec(`
    create role anon;
    create role authenticated;
    create role service_role bypassrls;
    create schema auth;
    create schema storage;
    grant usage on schema auth, storage to authenticated, anon;
    create table auth.users (id uuid primary key, raw_user_meta_data jsonb default '{}');
    create function auth.uid() returns uuid language sql stable as $$
      select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid
    $$;
    create table storage.buckets (
      id text primary key, name text not null, public boolean not null,
      file_size_limit bigint, allowed_mime_types text[]
    );
    create table storage.objects (
      id uuid primary key default gen_random_uuid(),
      bucket_id text references storage.buckets(id), name text not null, metadata jsonb,
      unique (bucket_id, name)
    );
    alter table storage.objects enable row level security;
    grant select, insert, update, delete on storage.objects to authenticated;
  `);
  await db.exec(await readFile(new URL('../migrations/202612100001_vericlaim_intake.sql', import.meta.url), 'utf8'));
  await db.exec(await readFile(new URL('../seed.sql', import.meta.url), 'utf8'));
  await db.query(`insert into auth.users (id, raw_user_meta_data) values ($1, '{"display_name":"Demo investigator"}'), ($2, '{}')`, [owner, other]);
  const bucket = (await db.query(`select public, file_size_limit from storage.buckets where id='claim-attachments'`)).rows[0];
  assert.equal(bucket.public, false);
  assert.equal(Number(bucket.file_size_limit), 20 * 1024 * 1024);

  await asUser(owner);
  assert.equal(await count('select count(*) from public.profiles'), 1);
  assert.equal(await count('select count(*) from public.policies'), 5);
  await denied(() => db.exec(`update public.profiles set role='administrator'`), '42501');
  await denied(() => db.exec(`update public.policies set deductible_eur=0`), '42501');

  await insertDraft(claim, 'CLM-SQL-001');
  await denied(() => insertDraft(reserve, 'CLM-SQL-001'), '23505');
  await denied(() => db.exec(`update public.claims set status='submitted', submitted_at=now(), declared_at=now()`), '42501');
  await denied(() => reserveAttachment(estimate, declarationPath, 'repair_estimate', 'txt', 'text/plain'), '23514');
  await denied(() => reserveAttachment(estimate, estimatePath, 'repair_estimate', 'txt', 'application/pdf'), '23514');
  await reserveAttachment(estimate, estimatePath, 'repair_estimate', 'txt', 'text/plain');
  await reserveAttachment(declaration, declarationPath, 'accident_declaration', 'pdf', 'application/pdf');
  await denied(() => db.query(`update public.attachments set upload_status='uploaded' where id=$1`, [estimate]), '23514');
  await denied(() => db.query('select * from public.submit_claim($1)', [claim]), '23514');
  await denied(() => db.exec(`insert into storage.objects (bucket_id, name) values ('claim-attachments','arbitrary.txt')`), '42501');

  await db.query(`insert into storage.objects (bucket_id, name, metadata)
    values ('claim-attachments',$1,'{"size":124,"mimetype":"text/plain; charset=utf-8"}'),
           ('claim-attachments',$2,'{"size":124,"mimetype":"application/pdf"}')`, [estimatePath, declarationPath]);
  await db.exec(`update public.attachments set upload_status='uploaded'`);
  assert.equal(await count('select count(*) from storage.objects'), 2);
  assert.equal((await db.query('delete from storage.objects where name=$1', [estimatePath])).affectedRows, 0);

  await reserveAttachment(extra, extraPath, 'supporting_document', 'json', 'application/json');
  await db.query(`insert into storage.objects (bucket_id, name, metadata)
    values ('claim-attachments',$1,'{"size":100,"mimetype":"application/json"}')`, [extraPath]);
  await denied(() => db.query(`update public.attachments set upload_status='uploaded' where id=$1`, [extra]), '23514');
  await db.query(`update public.attachments set upload_status='deleting' where id=$1`, [extra]);
  await denied(() => db.query('select * from public.submit_claim($1)', [claim]), '23514');
  await denied(() => db.query('delete from public.attachments where id=$1', [extra]), '23514');
  assert.equal((await db.query('delete from storage.objects where name=$1', [extraPath])).affectedRows, 1);
  assert.equal((await db.query('delete from public.attachments where id=$1', [extra])).affectedRows, 1);

  await asUser(other);
  assert.equal(await count('select count(*) from public.claims'), 0);
  assert.equal(await count('select count(*) from public.attachments'), 0);
  assert.equal(await count('select count(*) from storage.objects'), 0);
  await denied(() => db.query('select * from public.submit_claim($1)', [claim]), '42501');
  await insertDraft(reserve, 'CLM-SQL-001');

  await asUser(owner);
  await denied(() => db.query(`select * from public.submit_claim($1, '2000-01-01')`, [claim]), '40001');
  await db.query(`update public.attachments set original_reference='same.txt' where claim_id=$1`, [claim]);
  await denied(() => db.query('select * from public.submit_claim($1)', [claim]), '23514');
  await db.query(`update public.attachments set original_reference=null where claim_id=$1`, [claim]);
  const result = (await db.query('select * from public.submit_claim($1, (select updated_at from public.claims where id=$1))', [claim])).rows[0];
  const retry = (await db.query('select * from public.submit_claim($1)', [claim])).rows[0];
  assert.equal(result.status, 'submitted');
  assert.equal(String(retry.submitted_at), String(result.submitted_at));
  assert.deepEqual(result.validation_warnings, []);
  assert.equal(await count('select count(*) from storage.objects'), 2);
  assert.equal((await db.query(`update public.attachments set upload_status='deleting' where id=$1`, [estimate])).affectedRows, 0);
  await denied(() => db.query(`insert into public.investigations (claim_id,status) values ($1,'completed')`, [claim]), '42501');

  await db.exec('reset role; set role service_role;');
  assert.equal(await count('select count(*) from public.claims'), 2);
  await db.query(`insert into public.investigations (claim_id,status,result) values ($1,'queued',null)`, [claim]);
  await asUser(owner);
  assert.equal(await count('select count(*) from public.investigations'), 1);
  await asUser(other);
  assert.equal(await count('select count(*) from public.investigations'), 0);
  const withMissing = (await db.query('select * from public.submit_claim($1)', [reserve])).rows[0];
  assert.match(withMissing.validation_warnings[0], /Repair estimate missing/);

  await db.exec('reset role; set role anon;');
  await denied(() => db.query('select * from public.claims'), '42501');
  await denied(() => db.query('select * from public.submit_claim($1)', [claim]), '42501');
  console.log('PASS: PostgreSQL migration, synthetic seed, two-owner isolation, document metadata and object checks, idempotent submission, missing evidence, and investigation permissions.');
} catch (error) {
  console.error('FAIL:', error.code ?? '', error.message, error.detail ?? '', error.where ?? '');
  process.exitCode = 1;
} finally {
  await db.close();
}
