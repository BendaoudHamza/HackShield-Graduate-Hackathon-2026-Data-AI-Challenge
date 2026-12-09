"use client";
import { useState } from "react";
import {
  ActionForm,
  Field,
  Panel,
  Empty,
  api,
  roles,
  type Dashboard,
  type User,
} from "./shared";
export function Accounts({ d, reload }: { d: Dashboard; reload: () => void }) {
  const admin = d.user.role === "admin",
    rows = d.accounts || [];
  const [selected, set] = useState<User | null>(null);
  return (
    <div className="cs-split">
      <Panel title={admin ? "Account directory" : "Assigned customers"}>
        {rows.map((a) => (
          <button className="cs-person" key={a.username} onClick={() => set(a)}>
            <span className="cs-avatar">
              {a.username.slice(0, 2).toUpperCase()}
            </span>
            <span>
              <strong>{a.username}</strong>
              <small>{a.email}</small>
            </span>
            <em>{a.active ? roles[a.role] : "Inactive"}</em>
          </button>
        ))}
        {!rows.length && (
          <Empty>
            Customers you create or receive by assignment appear here.
          </Empty>
        )}
      </Panel>
      <div className="cs-stack">
        <Panel title="Create account">
          <ActionForm
            run={(f) => api("/accounts", "POST", Object.fromEntries(f))}
            label="Create account"
            after={reload}
          >
            <Field name="Username">
              <input
                name="username"
                required
                pattern="[a-z0-9][a-z0-9_\-]{1,47}"
                autoComplete="off"
              />
            </Field>
            <Field name="Email address">
              <input name="email" type="email" required />
            </Field>
            <Field name="Initial password">
              <input
                name="password"
                type="password"
                minLength={12}
                required
                autoComplete="new-password"
                placeholder="At least 12 characters"
              />
            </Field>
            <Field name="Role">
              <select name="role">
                <option value="customer">Customer</option>
                {admin && (
                  <>
                    <option value="investigator">Investigator</option>
                    <option value="admin">Administrator</option>
                  </>
                )}
              </select>
            </Field>
          </ActionForm>
        </Panel>
        {selected && (
          <Panel title={selected.username}>
            {admin ? (
              <ActionForm
                key={selected.username}
                label="Save account"
                after={() => {
                  set(null);
                  reload();
                }}
                run={(f) =>
                  api("/accounts/" + selected.username, "PATCH", {
                    active: f.get("active") === "on",
                    role: f.get("role"),
                    ...(f.get("role") === "customer"
                      ? { manager: f.get("manager") || null }
                      : {}),
                    ...(f.get("password")
                      ? { password: f.get("password") }
                      : {}),
                  })
                }
              >
                <Field name="Role">
                  <select name="role" defaultValue={selected.role}>
                    {["customer", "investigator", "admin"].map((r) => (
                      <option key={r}>{r}</option>
                    ))}
                  </select>
                </Field>
                <Field name="Customer’s investigator">
                  <select name="manager" defaultValue={selected.manager || ""}>
                    <option value="">Unassigned</option>
                    {rows
                      .filter((a) => a.active && a.role === "investigator")
                      .map((a) => (
                        <option key={a.username}>{a.username}</option>
                      ))}
                  </select>
                </Field>
                <Field name="Reset password">
                  <input
                    name="password"
                    type="password"
                    minLength={12}
                    placeholder="Leave blank to keep password"
                    autoComplete="new-password"
                  />
                </Field>
                <label>
                  <input
                    type="checkbox"
                    name="active"
                    defaultChecked={selected.active}
                  />{" "}
                  Active account
                </label>
              </ActionForm>
            ) : (
              <p>
                {selected.email} ·{" "}
                {
                  d.claims.filter((c) => c.customer === selected.username)
                    .length
                }{" "}
                assigned claims
              </p>
            )}
          </Panel>
        )}
      </div>
    </div>
  );
}
