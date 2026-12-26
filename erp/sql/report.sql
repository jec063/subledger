-- One row per submitted invoice or return. Dates in the synthetic supplier reference
-- identify the service period independently of the accounting posting date.
create or replace view finance.invoices as
select org,id,body->>'supplier' supplier,body->>'currency' currency,
 body#>>'{items,0,item_code}' code,body#>>'{items,0,cost_center}' center,
 body#>>'{items,0,expense_account}' expense,body->>'credit_to' payable,
 body->>'bill_no' reference,split_part(body->>'bill_no','/',2)::date bill,
 (body->>'posting_date')::date posted,(body->>'due_date')::date due,
 (body->>'net_total')::numeric net,(body->>'total_taxes_and_charges')::numeric tax,
 (body->>'grand_total')::numeric gross,(body->>'outstanding_amount')::numeric outstanding,
 nullif(body->>'return_against','') original,body#>>'{items,0,purchase_order}' po
from landing.document where kind='Purchase Invoice' and body->>'docstatus'='1';

-- One row per allocated payment. The connector rejects multiple references.
create or replace view finance.payments as
select org,id,body#>>'{references,0,reference_name}' invoice,
 (body->>'paid_amount')::numeric paid,body->>'paid_from_account_currency' currency,
 body->>'paid_from' bank,body->>'paid_to' payable,(body->>'posting_date')::date posted
from landing.document where kind='Payment Entry' and body->>'docstatus'='1';

-- One row per original invoice. Credits have signed values.
create or replace view finance.balances as
with p as (select org,invoice id,currency,sum(paid) paid from finance.payments group by 1,2,3),
 c as (select org,original id,currency,sum(gross) credit from finance.invoices where original is not null group by 1,2,3)
select i.*,coalesce(paid,0) paid,coalesce(credit,0) credit,
 gross+coalesce(credit,0)-coalesce(paid,0) calculated,
 case when outstanding=0 then 'Closed' when paid>0 then 'Partial' else 'Unpaid' end status,
 case when outstanding=0 then 'Closed' when due>=date '2027-06-30' then 'Current'
 when due>=date '2027-06-30'-30 then '1-30' when due>=date '2027-06-30'-60 then '31-60'
 when due>=date '2027-06-30'-90 then '61-90' else '91+' end age
from finance.invoices i left join p using(org,id,currency) left join c using(org,id,currency)
where original is null;

-- One row per expected or observed service date and item. No joins to GL lines.
create or replace view finance.variance as
with a as (
 select org,code,bill,currency,string_agg(id,', ' order by id) ids,
 min(supplier) supplier,min(center) center,count(*) filter(where original is null) bills,
 sum(net) actual,sum(tax) tax,sum(gross) gross,sum(outstanding) outstanding,
 max(abs(posted-bill)) filter(where original is null) lag_days
 from finance.invoices group by 1,2,3,4)
select org,code,bill,currency,s.contract,coalesce(a.supplier,s.supplier) supplier,
 coalesce(a.center,s.center||' - HA') center,ids,coalesce(bills,0) bills,
 coalesce(s.amount,0) expected,coalesce(actual,0) actual,coalesce(actual,0)-coalesce(s.amount,0) variance,
 coalesce(tax,0) tax,coalesce(gross,0) gross,coalesce(outstanding,0) outstanding,lag_days
from landing.schedule s full join a using(org,code,bill,currency);

-- One row per posted month and currency, including months with only commitments.
create or replace view finance.monthly as
with flows as (
 select org,currency,bill d,amount expected,0 actual,0 paid from landing.schedule
 union all select org,currency,posted,0,net,0 from finance.invoices
 union all select org,currency,posted,0,0,paid from finance.payments),
 totals as (select org,currency,date_trunc('month',d)::date as month,sum(expected) expected,
 sum(actual) actual,sum(paid) paid from flows group by 1,2,3)
select *,actual-expected variance,sum(actual-expected) over(partition by org,currency order by month) running_variance from totals;

create or replace view finance.suppliers as
select org,currency,supplier,sum(net) spend,
 round(100*sum(net)/nullif(sum(sum(net)) over(partition by org,currency),0),2) share_pct
from finance.invoices group by 1,2,3;
create or replace view finance.centers as
select org,currency,center,sum(net) spend from finance.invoices group by 1,2,3;
create or replace view finance.ageing as
select org,currency,age,count(*) invoices,sum(outstanding) balance from finance.balances group by 1,2,3;

-- Signed changes in the payable liability. Also check the expense or bank leg.
create or replace view finance.controls as
with vouchers as (
 select org,id,currency,'Purchase Invoice' kind,payable,gross expected,expense other,net target from finance.invoices
 union all select org,id,currency,'Payment Entry',payable,-paid,bank,-paid from finance.payments),
 gl as (
 select org,body->>'voucher_no' id,body->>'voucher_type' kind,body->>'account' account,
 (body->>'debit')::numeric-(body->>'credit')::numeric movement
 from landing.document where kind='GL Entry' and body->>'is_cancelled'='0'),
 checks as (
 select org,id,kind,coalesce(currency,'AUD') currency,expected,target,
 sum(-movement) filter(where account=payable) actual,
 sum(movement) filter(where account=other) counterpart,sum(movement) imbalance
 from vouchers full join gl using(org,id,kind) group by 1,2,3,4,5,6)
select *,case when imbalance=0 and expected=actual and target=counterpart then 'PASS' else 'FAIL' end result from checks;

-- One row per control hit. The same voucher may need several actions.
create or replace view finance.exceptions as
with issues as (
 select org,currency,coalesce(ids,code||'/'||bill) source,bill,expected,actual,issue.*
 from finance.variance cross join lateral (values
 ('Missing invoice',bills=0,'No invoice for scheduled date','Check supplier statement and adjacent periods'),
 ('Duplicate invoice',bills>1,'Multiple bills for the same service date','Compare supplier references before payment'),
 ('Unexpected charge',contract is null and not exists(select from landing.schedule s where s.code=variance.code),'Item outside portfolio','Request authorisation and contract'),
 ('Incorrect period',(contract is null and exists(select from landing.schedule s where s.code=variance.code)) or lag_days>7,'Unscheduled date or posting beyond seven days','Check service date against order'),
 ('Incorrect amount',contract is not null and variance<>0 and bills>0,'Net charges differ after credits','Trace quantities and adjustments')
 ) issue(category,flag,explanation,investigation) where flag
 union all
 select i.org,i.currency,i.id,i.bill,expected.amount,i.net,issue.*
 from finance.invoices i left join landing.schedule expected using(org,currency,code,bill)
 cross join lateral (values
 ('Unmatched supplier',not exists(select from landing.schedule s where s.supplier=i.supplier and s.code=i.code),'Supplier and item not on contract','Verify supplier master and procurement approval'),
 ('Missing allocation',i.center is null or i.center='Unallocated - HA','No responsible department','Obtain cost owner approval'),
 ('Contract price',expected.amount<>i.net and i.original is null and not exists(select from finance.invoices c where c.original=i.id and c.net+i.net=expected.amount),'Single service unit differs from agreed rate','Check contract amendment or credit')
 ) issue(category,flag,explanation,investigation) where flag
 union all
 select org,currency,id,bill,case when category='Payable mismatch' then calculated else 0 end,outstanding,issue.*
 from finance.balances cross join lateral (values
 ('Overdue',outstanding>0 and due<date '2027-06-30','Open after due date','Check payment approval and dispute status'),
 ('Partial payment',paid>0 and outstanding>0,'Allocation covers part of gross obligation','Confirm instalment terms'),
 ('Payable mismatch',calculated<>outstanding,'Invoice plus credits less payments differs from ERP','Inspect payment allocation')
 ) issue(category,flag,explanation,investigation) where flag
 union all
 select org,currency,id,null::date,case when imbalance<>0 then 0 when actual=expected then target else expected end,
 case when imbalance<>0 then imbalance when actual=expected then counterpart else actual end,
 'Ledger mismatch',true,'Unbalanced or unmatched voucher leg','Inspect voucher, accounts and reversal status'
 from finance.controls where result='FAIL')
select org,currency,source,bill,category,expected,actual,actual-expected variance,explanation,investigation from issues;

create or replace view finance.references_missing as
select i.id,ref.kind from finance.invoices i cross join lateral (values
 ('Supplier',supplier),('Item',code),('Account',expense),('Account',payable),('Cost Center',center),
 ('Purchase Order',po),('Purchase Invoice',original)) ref(kind,key)
where (ref.key is not null or ref.kind in ('Supplier','Item','Account') or (ref.kind='Purchase Order' and original is null))
and not exists(select from landing.document d where d.org=i.org and d.kind=ref.kind and d.id=ref.key)
union all select p.id,'Purchase Invoice' from finance.payments p where not exists(select from finance.invoices i where i.id=p.invoice and i.org=p.org);
