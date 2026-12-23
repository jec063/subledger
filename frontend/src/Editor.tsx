import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { useList, useWorkspace, useWrite, type Contract } from "./api";
import { Empty, ErrorText } from "./ui";
import { dateText, label, money, today } from "./format";
export const validPrice = (s: string, code: string) =>
  z
    .string()
    .regex(
      code === "JPY" ? /^(0|[1-9]\d{0,8})$/ : /^(0|[1-9]\d{0,8})(\.\d{1,2})?$/,
    )
    .safeParse(s).success;
type Draft = {
  name: string;
  vendor_id: string;
  plan_id: string;
  department_id: string;
  unit_price: string;
  quantity: string;
  start_date: string;
  end_date: string;
  auto_renew: boolean;
};
export default function Editor({
  row,
  close,
}: {
  row?: Contract;
  close: () => void;
}) {
  const vendors = useList<"VendorOut">("/vendors"),
    plans = useList<"PlanOut">("/plans"),
    depts = useList<"DepartmentOut">("/departments");
  const { day, org } = useWorkspace();
  const {
    register,
    watch,
    setValue,
    handleSubmit,
    formState: { errors },
  } = useForm<Draft>({
    defaultValues: {
      name: row?.name,
      vendor_id: row?.vendor_id,
      plan_id: row?.plan_id,
      department_id: row?.department_id || "",
      unit_price: row?.unit_price,
      quantity: String(row?.quantity || 1),
      start_date: row?.start_date || day,
      end_date: row?.end_date || "",
      auto_renew: row?.auto_renew ?? true,
    },
  });
  const [review, setReview] = useState<Draft>();
  const write = useWrite(close);
  const vendor = watch("vendor_id"),
    planId = watch("plan_id"),
    plan = plans.find((p) => p.id === planId),
    flat = plan?.pricing_model === "FLAT_RATE";
  if (!row && !plans.some((p) => p.active))
    return <Empty>Create a vendor and active plan under Vendors first.</Empty>;
  if (review && plan)
    return (
      <form
        onSubmit={(e) => {
          e.preventDefault();
          const { vendor_id, plan_id, start_date, ...fields } = review;
          write.mutate({
            path: "/subscriptions" + (row ? "/" + row.id : ""),
            method: row ? "PATCH" : "POST",
            body: {
              ...fields,
              quantity: flat ? 1 : Number(review.quantity),
              department_id: review.department_id || null,
              end_date: review.end_date || null,
              ...(row ? {} : { vendor_id, plan_id, start_date }),
            },
          });
        }}
      >
        <h3>Review contract</h3>
        <p>
          {review.name} · {plan.name}
        </p>
        <p>
          {flat ? "Flat rate" : review.quantity + " seats"} ·{" "}
          {money(review.unit_price, plan.currency)} {flat ? "" : "per seat"} ·{" "}
          {label(plan.billing_frequency)}
        </p>
        <p>
          From {dateText(review.start_date)}
          {review.end_date
            ? " until " + dateText(review.end_date) + " (exclusive)"
            : ""}
          . Auto-renewal {review.auto_renew ? "on" : "off"}.
        </p>
        <ErrorText error={write.error} />
        <div className="actions">
          <button type="button" onClick={() => setReview(undefined)}>
            Back
          </button>
          <button className="primary" disabled={write.isPending}>
            Confirm {row ? "changes" : "subscription"}
          </button>
        </div>
      </form>
    );
  return (
    <form onSubmit={handleSubmit((draft) => setReview(draft))}>
      <label>
        Subscription name
        <input
          required
          maxLength={120}
          placeholder="e.g. Design workspace"
          {...register("name", {
            validate: (v) => !!v.trim() || "Enter a name",
          })}
        />
        {errors.name?.message}
      </label>
      <div className="pair">
        <label>
          Vendor
          <select
            required
            disabled={!!row}
            {...register("vendor_id", {
              onChange: () => {
                setValue("plan_id", "");
                setValue("unit_price", "");
              },
            })}
          >
            <option value="">Select vendor</option>
            {vendors.map((v) => (
              <option value={v.id} key={v.id}>
                {v.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Plan
          <select
            required
            disabled={!!row || !vendor}
            {...register("plan_id", {
              onChange: (e) => {
                const selected = plans.find((p) => p.id === e.target.value);
                setValue("unit_price", selected?.default_unit_price || "");
                setValue("quantity", "1");
              },
            })}
          >
            <option value="">Select plan</option>
            {plans
              .filter((p) => p.vendor_id === vendor && (row || p.active))
              .map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
          </select>
        </label>
      </div>
      <label>
        Department
        <select {...register("department_id")}>
          <option value="">Unallocated</option>
          {depts.map((d) => (
            <option value={d.id} key={d.id}>
              {d.name}
            </option>
          ))}
        </select>
      </label>
      {plan && (
        <small>
          {label(plan.pricing_model)} · {label(plan.billing_frequency)} ·{" "}
          {plan.currency}
        </small>
      )}
      <div className="pair">
        <label>
          Unit price {plan?.currency}
          <input
            required
            inputMode="decimal"
            placeholder="0.00"
            {...register("unit_price", {
              validate: (v) =>
                validPrice(v, plan?.currency || "") ||
                "Enter a non-negative price with valid currency precision.",
            })}
          />
          <span className="err">{errors.unit_price?.message}</span>
        </label>
        <label>
          Quantity
          <input
            required
            type="number"
            min={1}
            max={1000000}
            readOnly={flat}
            {...register("quantity")}
          />
        </label>
      </div>
      <div className="pair">
        <label>
          Start date
          <input
            type="date"
            required
            readOnly={!!row}
            {...register("start_date")}
          />
        </label>
        <label>
          End date (exclusive)
          <input
            type="date"
            required={!watch("auto_renew")}
            {...register("end_date", {
              validate: (v) =>
                !v ||
                (v > watch("start_date") &&
                  (!row || v > today(org.timezone))) ||
                "Choose a later end date.",
            })}
          />
          <span className="err">{errors.end_date?.message}</span>
        </label>
      </div>
      <label className="inline">
        <input type="checkbox" {...register("auto_renew")} />
        Automatic renewal
      </label>
      {!watch("auto_renew") && (
        <small>
          A fixed term requires an end date and produces no renewal projections.
        </small>
      )}
      <div className="actions">
        <button type="button" onClick={close}>
          Cancel
        </button>
        <button className="primary">
          Review {row ? "changes" : "subscription"}
        </button>
      </div>
    </form>
  );
}
