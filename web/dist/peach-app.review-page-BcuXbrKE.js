(function() {
	try {
		var e = typeof globalThis < "u" ? globalThis : typeof window < "u" ? window : typeof global < "u" ? global : typeof self < "u" ? self : {}, t = new e.Error().stack;
		t && (e._sentryDebugIds = e._sentryDebugIds || {}, e._sentryDebugIds[t] = "7ef1386a-ff2c-4fe5-a186-2a09fed1d503", e._sentryDebugIdIdentifier = "sentry-dbid-7ef1386a-ff2c-4fe5-a186-2a09fed1d503");
	} catch {}
})();
import { Button as e, Ct as t, EmptyState as n, Input as r, Note as i, P7 as a, __toESM as o, apiGet as s, apiSend as c, dZ as l, errorMessage as u, fa as d, localTime as f, queryClient as p, require_jsx_runtime as m, require_react as h, s7 as g, t as _, useMutation as v, useQuery as y } from "./peach-app.js";
import { Page as b } from "./peach-app.page-QAncjzM1.js";
// src/react/ai-filename-guess/review.ts
var x = /* @__PURE__ */ o(h(), 1), S = "/api/ai-filename-guess/review-queue", C = "/api/ai-filename-guess/review-queue/decide", w = ["ai-filename-guess", "review-queue"], T = (e) => s(S, e), E = (e) => c(C, e), D = (e) => e.split(/[,\n]/).map((e) => e.trim()).filter(Boolean), O = m(), k = (e) => Math.round(e * 100), A = (e) => {
	switch (e) {
		case "accepted": return _("settings:aiFilenameReview.acceptDone");
		case "modified_accepted": return _("settings:aiFilenameReview.acceptChangesDone");
		default: return _("settings:aiFilenameReview.rejectDone");
	}
};
function j({ item: n, busy: i, onDecide: o }) {
	let [s, c] = (0, x.useState)(n.code ?? ""), [l, u] = (0, x.useState)(n.title ?? ""), [d, p] = (0, x.useState)(n.performers.join(", ")), m = D(d);
	return /* @__PURE__ */ (0, O.jsxs)("section", {
		"data-ai-review-item": n.guess_id,
		className: "flex flex-col gap-4 rounded-floating border border-separator-border bg-background-secondary-default p-5",
		children: [
			/* @__PURE__ */ (0, O.jsxs)("div", {
				className: "flex flex-wrap items-start justify-between gap-3",
				children: [/* @__PURE__ */ (0, O.jsxs)("div", {
					className: "min-w-0",
					children: [/* @__PURE__ */ (0, O.jsx)("p", {
						className: "text-caption-1-regular text-text-tertiary",
						children: _("settings:aiFilenameReview.originalFilename")
					}), /* @__PURE__ */ (0, O.jsx)("p", {
						className: "font-mono text-body-medium wrap-anywhere text-text-primary",
						children: n.filename
					})]
				}), /* @__PURE__ */ (0, O.jsx)("span", {
					className: "rounded-sm bg-background-primary-hover px-2 py-1 text-caption-1-regular text-text-secondary",
					children: _("settings:aiFilenameReview.confidenceValue", { percent: k(n.confidence) })
				})]
			}),
			/* @__PURE__ */ (0, O.jsx)("p", {
				className: "text-caption-1-regular text-text-tertiary",
				children: _("settings:aiFilenameReview.guessMeta", {
					provider: n.provider,
					model: n.model,
					time: f(n.created_at)
				})
			}),
			/* @__PURE__ */ (0, O.jsxs)("div", {
				className: "flex flex-wrap gap-3",
				children: [
					/* @__PURE__ */ (0, O.jsxs)("label", {
						className: "flex min-w-56 flex-1 flex-col gap-1 text-caption-1-regular text-text-tertiary",
						children: [_("settings:aiFilenameReview.code"), /* @__PURE__ */ (0, O.jsx)(r, {
							"aria-label": _("settings:aiFilenameReview.code"),
							value: s,
							onChange: c
						})]
					}),
					/* @__PURE__ */ (0, O.jsxs)("label", {
						className: "flex min-w-56 flex-1 flex-col gap-1 text-caption-1-regular text-text-tertiary",
						children: [_("settings:aiFilenameReview.titleField"), /* @__PURE__ */ (0, O.jsx)(r, {
							"aria-label": _("settings:aiFilenameReview.titleField"),
							value: l,
							onChange: u
						})]
					}),
					/* @__PURE__ */ (0, O.jsxs)("label", {
						className: "flex min-w-56 flex-1 flex-col gap-1 text-caption-1-regular text-text-tertiary",
						children: [_("settings:aiFilenameReview.performers"), /* @__PURE__ */ (0, O.jsx)(r, {
							"aria-label": _("settings:aiFilenameReview.performers"),
							value: d,
							onChange: p,
							placeholder: _("settings:aiFilenameReview.performersHint")
						})]
					})
				]
			}),
			/* @__PURE__ */ (0, O.jsxs)("p", {
				className: "text-body-2-regular text-text-secondary wrap-anywhere",
				children: [
					/* @__PURE__ */ (0, O.jsx)("b", {
						className: "text-text-primary",
						children: _("settings:aiFilenameReview.basis")
					}),
					" ",
					n.basis || _("settings:aiFilenameReview.unknown")
				]
			}),
			/* @__PURE__ */ (0, O.jsxs)("div", {
				className: "flex flex-wrap gap-2",
				children: [
					/* @__PURE__ */ (0, O.jsxs)(e, {
						size: "small",
						disabled: i,
						onClick: () => o({
							item: n,
							decision: "accepted",
							code: n.code ?? "",
							title: n.title ?? "",
							performers: n.performers
						}),
						children: [/* @__PURE__ */ (0, O.jsx)(g, { "aria-hidden": !0 }), _("settings:aiFilenameReview.accept")]
					}),
					/* @__PURE__ */ (0, O.jsxs)(e, {
						size: "small",
						variant: "secondary",
						disabled: i,
						onClick: () => o({
							item: n,
							decision: "modified_accepted",
							code: s,
							title: l,
							performers: m
						}),
						children: [/* @__PURE__ */ (0, O.jsx)(t, { "aria-hidden": !0 }), _("settings:aiFilenameReview.acceptChanges")]
					}),
					/* @__PURE__ */ (0, O.jsxs)(e, {
						size: "small",
						variant: "secondary",
						disabled: i,
						onClick: () => o({
							item: n,
							decision: "rejected"
						}),
						children: [/* @__PURE__ */ (0, O.jsx)(a, { "aria-hidden": !0 }), _("settings:aiFilenameReview.reject")]
					})
				]
			})
		]
	});
}
function M({ toast: t }) {
	let r = y({
		queryKey: w,
		queryFn: ({ signal: e }) => T(e)
	}), a = v({
		mutationFn: (e) => E({
			guess_id: e.item.guess_id,
			decision: e.decision,
			...e.code === void 0 ? {} : { code: e.code },
			...e.title === void 0 ? {} : { title: e.title },
			...e.performers === void 0 ? {} : { performers: e.performers }
		}),
		onSuccess: (e, n) => {
			p.invalidateQueries({ queryKey: w }), t(A(e.status || n.decision));
		}
	}), o = r.data?.items ?? [];
	return /* @__PURE__ */ (0, O.jsxs)(b, { children: [
		/* @__PURE__ */ (0, O.jsxs)("header", {
			className: "flex flex-wrap items-start justify-between gap-3",
			children: [/* @__PURE__ */ (0, O.jsxs)("div", {
				className: "flex max-w-board flex-col gap-1",
				children: [/* @__PURE__ */ (0, O.jsx)("h2", {
					className: "text-title-3-semibold text-text-primary",
					children: _("settings:aiFilenameReview.title")
				}), /* @__PURE__ */ (0, O.jsx)("p", {
					className: "text-body-2-regular text-text-secondary",
					children: _("settings:aiFilenameReview.description")
				})]
			}), /* @__PURE__ */ (0, O.jsxs)(e, {
				size: "small",
				variant: "secondary",
				disabled: r.isFetching,
				onClick: () => {
					r.refetch();
				},
				children: [/* @__PURE__ */ (0, O.jsx)(l, { "aria-hidden": !0 }), _("settings:aiFilenameReview.refresh")]
			})]
		}),
		a.isError ? /* @__PURE__ */ (0, O.jsx)(i, {
			tone: "error",
			title: _("settings:aiFilenameReview.decisionFailed"),
			children: u(a.error)
		}) : null,
		r.isError ? /* @__PURE__ */ (0, O.jsx)(i, {
			tone: "error",
			title: _("settings:aiFilenameReview.loadFailed"),
			children: u(r.error)
		}) : null,
		r.isPending ? /* @__PURE__ */ (0, O.jsx)("p", {
			role: "status",
			className: "text-body-2-regular text-text-tertiary",
			children: _("settings:aiFilenameReview.loading")
		}) : null,
		r.data && o.length === 0 ? /* @__PURE__ */ (0, O.jsx)(n, {
			icon: d,
			title: _("settings:aiFilenameReview.empty"),
			children: _("settings:aiFilenameReview.emptyHint")
		}) : null,
		/* @__PURE__ */ (0, O.jsx)("div", {
			className: "flex flex-col gap-4",
			children: o.map((e) => /* @__PURE__ */ (0, O.jsx)(j, {
				item: e,
				busy: a.isPending,
				onDecide: (e) => a.mutate(e)
			}, e.guess_id))
		})
	] });
}
export { M as AiFilenameReviewPage };

//# debugId=7ef1386a-ff2c-4fe5-a186-2a09fed1d503