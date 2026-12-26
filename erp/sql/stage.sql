create schema if not exists landing;
create schema if not exists finance;
-- Dedicated warehouse. A second company or source must use a different database.
create table if not exists landing.binding(
 singleton boolean primary key default true check(singleton),
 org uuid not null unique, company text not null, origin text not null
);
create table if not exists landing.document(
 org uuid references landing.binding(org), kind text, id text,
 modified timestamp not null, extracted timestamptz not null default clock_timestamp(),
 body jsonb not null, primary key(org,kind,id),
 check(body->>'name'=id and body->>'doctype'=kind)
);
create index if not exists changed on landing.document(org,kind,modified);
create table if not exists landing.schedule(
 org uuid references landing.binding(org),code text,contract uuid not null,supplier text not null,
 center text not null,bill date,amount numeric(16,2) not null,currency text not null,
 primary key(org,code,bill)
);
