(function() {
	try {
		var e = typeof globalThis < "u" ? globalThis : typeof window < "u" ? window : typeof global < "u" ? global : typeof self < "u" ? self : {}, t = new e.Error().stack;
		t && (e._sentryDebugIds = e._sentryDebugIds || {}, e._sentryDebugIds[t] = "bce65f41-746c-42f2-b8fc-08ca2a987e6b", e._sentryDebugIdIdentifier = "sentry-dbid-bce65f41-746c-42f2-b8fc-08ca2a987e6b");
	} catch {}
})();
import { Button as e, EmptyState as t, Gg as n, HN as r, LinkButton as i, Note as a, confirmModal as o, dZ as s, errorMessage as c, fa as l, queryClient as u, require_jsx_runtime as d, t as f, useMutation as p, useQuery as m } from "./peach-app.js";
import { Page as h } from "./peach-app.page-QAncjzM1.js";
import { BATCH_KEY as g, batchActive as _, batchErrorText as v, batchStatusText as y, cancelBatch as b, fetchBatch as x, startBatch as S } from "./peach-app.batch-C7_W_T_W.js";
// src/react/ai-filename-guess/batch-page.tsx
var C = d(), w = (e) => e.status === "rate_limited" ? "warning" : e.status === "failed" ? "error" : e.status === "complete" ? "success" : "neutral";
function T({ batch: t, busy: n, onCancel: i }) {
	return /* @__PURE__ */ (0, C.jsx)("section", {
		"data-ai-batch-progress": t.batch_id,
		className: "flex flex-col gap-3 rounded-floating border border-separator-border bg-background-secondary-default p-5",
		children: /* @__PURE__ */ (0, C.jsxs)("div", {
			className: "flex flex-wrap items-center justify-between gap-3",
			children: [/* @__PURE__ */ (0, C.jsxs)("div", {
				className: "flex flex-col gap-1",
				children: [
					/* @__PURE__ */ (0, C.jsx)("p", {
						className: "text-body-medium text-text-primary",
						children: y(t)
					}),
					/* @__PURE__ */ (0, C.jsx)("p", {
						className: "text-caption-1-regular text-text-secondary tabular-nums",
						children: f("settings:aiFilenameBatch.progress", {
							processed: t.processed,
							total: t.total
						})
					}),
					t.current_filename ? /* @__PURE__ */ (0, C.jsx)("p", {
						className: "font-mono text-caption-1-regular wrap-anywhere text-text-tertiary",
						children: f("settings:aiFilenameBatch.current", { name: t.current_filename })
					}) : null
				]
			}), /* @__PURE__ */ (0, C.jsx)(e, {
				size: "small",
				variant: "secondary",
				leadingIcon: r,
				disabled: n || t.status === "cancelling",
				onClick: i,
				children: f("settings:aiFilenameBatch.cancel")
			})]
		})
	});
}
function E({ batch: e }) {
	let t = e.last_error ? v(e.last_error) : "";
	return /* @__PURE__ */ (0, C.jsxs)(a, {
		tone: w(e),
		title: y(e),
		children: [/* @__PURE__ */ (0, C.jsx)("p", {
			className: "tabular-nums",
			children: f("settings:aiFilenameBatch.summary", {
				succeeded: e.succeeded,
				skipped: e.skipped,
				failed: e.failed
			})
		}), t ? /* @__PURE__ */ (0, C.jsx)("p", {
			role: "alert",
			children: t
		}) : null]
	});
}
function D({ toast: r }) {
	let d = m({
		queryKey: g,
		queryFn: ({ signal: e }) => x(e),
		refetchInterval: (e) => _(e.state.data?.batch) ? 1e3 : !1
	}), v = () => {
		d.refetch();
	}, y = p({
		mutationFn: S,
		onSuccess: (e) => {
			u.setQueryData(g, (t) => t && {
				...t,
				batch: e.batch
			}), u.invalidateQueries({ queryKey: g }), r(f("settings:aiFilenameBatch.startDone"));
		}
	}), w = p({
		mutationFn: b,
		onSuccess: (e) => {
			u.setQueryData(g, (t) => t && {
				...t,
				batch: e.batch
			}), u.invalidateQueries({ queryKey: g }), r(f("settings:aiFilenameBatch.cancelDone"));
		}
	}), D = d.data, O = D?.batch ?? null, k = _(O), A = y.isPending || w.isPending, j = async () => {
		if (!D || !D.total || k || A) return;
		let e = D.total > D.limit, { confirmed: t } = await o({
			title: f("settings:aiFilenameBatch.startTitle"),
			body: f(e ? "settings:aiFilenameBatch.startOverLimit" : "settings:aiFilenameBatch.startBody", {
				count: D.total,
				interval: D.interval,
				limit: D.limit
			}),
			confirmLabel: f("settings:aiFilenameBatch.start")
		});
		t && y.mutate();
	}, M = async () => {
		if (!O || A) return;
		let { confirmed: e } = await o({
			title: f("settings:aiFilenameBatch.cancelTitle"),
			body: f("settings:aiFilenameBatch.cancelBody"),
			confirmLabel: f("settings:aiFilenameBatch.cancel"),
			danger: !0
		});
		e && w.mutate(O.batch_id);
	}, N = y.error || w.error;
	return /* @__PURE__ */ (0, C.jsxs)(h, { children: [
		/* @__PURE__ */ (0, C.jsxs)("header", {
			className: "flex flex-wrap items-start justify-between gap-3",
			children: [/* @__PURE__ */ (0, C.jsxs)("div", {
				className: "flex max-w-board flex-col gap-1",
				children: [/* @__PURE__ */ (0, C.jsx)("h2", {
					className: "text-title-3-semibold text-text-primary",
					children: f("settings:aiFilenameBatch.title")
				}), /* @__PURE__ */ (0, C.jsx)("p", {
					className: "text-body-2-regular text-text-secondary",
					children: f("settings:aiFilenameBatch.description")
				})]
			}), /* @__PURE__ */ (0, C.jsxs)(e, {
				size: "small",
				variant: "secondary",
				disabled: d.isFetching || A,
				onClick: v,
				children: [/* @__PURE__ */ (0, C.jsx)(s, { "aria-hidden": !0 }), f("settings:aiFilenameBatch.refresh")]
			})]
		}),
		N ? /* @__PURE__ */ (0, C.jsx)(a, {
			tone: "error",
			title: f("settings:aiFilenameBatch.actionFailed"),
			children: c(N)
		}) : null,
		d.isError ? /* @__PURE__ */ (0, C.jsx)(a, {
			tone: "error",
			title: f("settings:aiFilenameBatch.loadFailed"),
			children: c(d.error)
		}) : null,
		d.isPending ? /* @__PURE__ */ (0, C.jsx)("p", {
			role: "status",
			className: "text-body-2-regular text-text-tertiary",
			children: f("settings:aiFilenameBatch.loading")
		}) : null,
		D ? /* @__PURE__ */ (0, C.jsxs)(C.Fragment, { children: [
			/* @__PURE__ */ (0, C.jsxs)("div", {
				className: "flex flex-wrap items-center justify-between gap-3 rounded-floating border border-separator-border bg-background-secondary-default p-5",
				children: [/* @__PURE__ */ (0, C.jsxs)("div", {
					className: "flex flex-col gap-1",
					children: [/* @__PURE__ */ (0, C.jsx)("p", {
						className: "text-body-medium text-text-primary tabular-nums",
						children: f("settings:aiFilenameBatch.eligibleTotal", { count: D.total })
					}), /* @__PURE__ */ (0, C.jsxs)("p", {
						className: "text-caption-1-regular text-text-secondary tabular-nums",
						children: [
							f("settings:aiFilenameBatch.pendingTotal", { count: D.pending_total }),
							" · ",
							f("settings:aiFilenameBatch.limitLine", {
								limit: D.limit,
								interval: D.interval
							})
						]
					})]
				}), /* @__PURE__ */ (0, C.jsx)(e, {
					size: "small",
					leadingIcon: n,
					disabled: !D.total || k || A || d.isFetching,
					onClick: () => {
						j();
					},
					children: f("settings:aiFilenameBatch.start")
				})]
			}),
			k && O ? /* @__PURE__ */ (0, C.jsx)(T, {
				batch: O,
				busy: A,
				onCancel: () => {
					M();
				}
			}) : null,
			!k && O ? /* @__PURE__ */ (0, C.jsx)(E, { batch: O }) : null,
			!k && D.total === 0 ? /* @__PURE__ */ (0, C.jsxs)(t, {
				icon: l,
				title: f("settings:aiFilenameBatch.emptyTitle"),
				children: [f("settings:aiFilenameBatch.emptyHint"), /* @__PURE__ */ (0, C.jsx)("div", {
					className: "mt-3",
					children: /* @__PURE__ */ (0, C.jsx)(i, {
						href: "/settings/ai_filename_guess",
						size: "small",
						children: f("settings:aiFilenameBatch.backToSettings")
					})
				})]
			}) : null,
			D.items.length ? /* @__PURE__ */ (0, C.jsxs)("section", {
				className: "flex flex-col gap-2",
				children: [
					/* @__PURE__ */ (0, C.jsx)("h3", {
						className: "text-body-medium text-text-primary",
						children: f("settings:aiFilenameBatch.listTitle")
					}),
					/* @__PURE__ */ (0, C.jsx)("p", {
						className: "text-caption-1-regular text-text-tertiary",
						children: f("settings:aiFilenameBatch.listHint")
					}),
					/* @__PURE__ */ (0, C.jsx)("ul", {
						className: "flex max-h-96 flex-col gap-1 overflow-y-auto rounded-floating border border-separator-border bg-background-secondary-default p-3",
						children: D.items.map((e) => /* @__PURE__ */ (0, C.jsx)("li", {
							className: "font-mono text-caption-1-regular wrap-anywhere text-text-secondary",
							children: e.name
						}, e.asset_id))
					})
				]
			}) : null
		] }) : null
	] });
}
export { D as AiFilenameBatchPage };

//# debugId=bce65f41-746c-42f2-b8fc-08ca2a987e6b