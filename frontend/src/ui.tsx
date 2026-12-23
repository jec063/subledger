import { QueryErrorResetBoundary } from "@tanstack/react-query";
import { Component, Suspense, useEffect, useRef, type ReactNode } from "react";
import {
  ArrowLeft,
  ArrowRight,
  CalendarDays,
  ChevronDown,
  Inbox,
  X,
} from "lucide-react";
import { useWorkspace } from "./api";
import { codes, dateText, initials, label } from "./format";
export function Brand() {
  return (
    <div className="brand">
      <img src="/mark.svg" width="33" alt="" />
      SubLedger
    </div>
  );
}
export function Loading() {
  return (
    <div className="skeleton" aria-busy="true" role="status">
      <span className="sr-only">Loading workspace</span>
      <div />
      <div />
      <div />
    </div>
  );
}
export function Empty({ children }: { children: ReactNode }) {
  return (
    <div className="empty">
      <Inbox size={28} />
      {children}
    </div>
  );
}
export function ErrorText({ error }: { error: Error | null }) {
  return error ? <p role="alert">{error.message}</p> : null;
}
class Boundary extends Component<
  { children: ReactNode; reset: () => void },
  { error: Error | null }
> {
  state: { error: Error | null } = { error: null };
  static getDerivedStateFromError(error: Error) {
    return { error };
  }
  render() {
    return this.state.error ? (
      <div className="panel pad">
        <ErrorText error={this.state.error} />
        <button
          onClick={() => {
            this.props.reset();
            this.setState({ error: null });
          }}
        >
          Retry
        </button>
      </div>
    ) : (
      this.props.children
    );
  }
}
export function Load({ children }: { children: ReactNode }) {
  return (
    <QueryErrorResetBoundary>
      {({ reset }) => (
        <Boundary reset={reset}>
          <Suspense fallback={<Loading />}>{children}</Suspense>
        </Boundary>
      )}
    </QueryErrorResetBoundary>
  );
}
export function Dialog({
  title,
  close,
  children,
}: {
  title: string;
  close: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = ref.current!;
    el.showModal();
    return () => el.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-label={title}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
    >
      <div className="between modal-title">
        <h2>{title}</h2>
        <button
          type="button"
          className="icon"
          aria-label="Close dialog"
          onClick={close}
        >
          <X />
        </button>
      </div>
      <Load>{children}</Load>
    </dialog>
  );
}
export function Choice({
  title,
  value,
  options,
  onChange,
}: {
  title: string;
  value: string;
  options: (string | [string, string])[];
  onChange: (v: string) => void;
}) {
  return (
    <label className="choice">
      <select
        aria-label={title}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      >
        {options.map((o) =>
          typeof o === "string" ? (
            <option key={o}>{o}</option>
          ) : (
            <option value={o[0]} key={o[0]}>
              {o[1]}
            </option>
          ),
        )}
      </select>
      <ChevronDown size={14} />
    </label>
  );
}
export function Header({
  title,
  children,
  report = false,
}: {
  title: string;
  children?: ReactNode;
  report?: boolean;
}) {
  const { org, day, reference, setReference } = useWorkspace();
  return (
    <header className="between">
      <div>
        <h1>{title}</h1>
        <div className="subline">
          {org.name}
          {report && (
            <>
              <span>·</span>
              <label className="date">
                <CalendarDays size={14} />
                {reference
                  ? reference === import.meta.env.VITE_REFERENCE_DATE
                    ? "Demo · "
                    : "As of "
                  : ""}
                {dateText(day)}
                <input
                  aria-label="Reference date"
                  type="date"
                  value={day}
                  min="1900-01-01"
                  max="9900-12-31"
                  onClick={(e) => e.currentTarget.showPicker?.()}
                  onChange={(e) => setReference(e.target.value)}
                />
              </label>
              {reference && (
                <button className="reset" onClick={() => setReference("")}>
                  Use today
                </button>
              )}
            </>
          )}
        </div>
      </div>
      <div className="actions">{children}</div>
    </header>
  );
}
export function Currency() {
  const { code, setCode } = useWorkspace();
  return (
    <Choice
      title="Reporting currency"
      value={code}
      options={codes}
      onChange={setCode}
    />
  );
}
export function WindowPicker() {
  const { days, setDays } = useWorkspace();
  return (
    <Choice
      title="Renewal window"
      value={String(days)}
      options={[7, 30, 90].map((d) => [String(d), "Next " + d + " days"])}
      onChange={(v) => setDays(+v)}
    />
  );
}
export function Pager({
  offset,
  size,
  more,
  go,
}: {
  offset: number;
  size: number;
  more: boolean;
  go: (n: number) => void;
}) {
  return offset || more ? (
    <div className="pager">
      <button
        type="button"
        disabled={!offset}
        onClick={() => go(offset - size)}
      >
        <ArrowLeft /> Previous
      </button>
      Page {offset / size + 1}
      <button type="button" disabled={!more} onClick={() => go(offset + size)}>
        Next <ArrowRight />
      </button>
    </div>
  ) : null;
}
export function Badge({ value }: { value: string }) {
  return <span className={"badge " + value}>{label(value)}</span>;
}
const colors: Record<string, string> = {
  Slack: "#692164",
  GitHub: "#242938",
  Salesforce: "#0078ba",
  Zoom: "#2361df",
  Notion: "#242938",
  "Microsoft 365": "#bd431d",
  HubSpot: "#c54f29",
  Figma: "#7641cd",
  Dropbox: "#165adc",
  Jira: "#135ad3",
};
export function VendorIcon({ name }: { name: string }) {
  return (
    <span
      aria-hidden
      className="vendorIcon"
      style={{ background: colors[name] || "#536479" }}
    >
      {initials(name)}
    </span>
  );
}
