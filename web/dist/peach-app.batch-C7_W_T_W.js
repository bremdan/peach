(function() {
	try {
		var e = typeof globalThis < "u" ? globalThis : typeof window < "u" ? window : typeof global < "u" ? global : typeof self < "u" ? self : {}, t = new e.Error().stack;
		t && (e._sentryDebugIds = e._sentryDebugIds || {}, e._sentryDebugIds[t] = "686a5339-1222-4f88-9f80-9d3528b99dab", e._sentryDebugIdIdentifier = "sentry-dbid-686a5339-1222-4f88-9f80-9d3528b99dab");
	} catch {}
})();
import { apiGet as e, apiSend as t, t as n } from "./peach-app.js";
// src/react/ai-filename-guess/batch.ts
var r = "/api/ai-filename-guess/batch", i = ["ai-filename-guess", "batch"], a = (t) => e(r, t), o = () => t(r, { action: "start" }), s = (e) => t(r, {
	action: "cancel",
	batch_id: e
}), c = (e) => e?.status === "running" || e?.status === "cancelling", l = {
	rate_limited: "rateLimited",
	insufficient_balance: "insufficientBalance",
	invalid_key: "invalidKey",
	timeout: "timeout",
	unavailable: "unavailable",
	invalid_api_response: "invalidResponse",
	missing_key: "missingKey",
	unexpected: "unexpected"
}, u = (e) => l[e] || "unknown", d = (e) => {
	switch (e.status) {
		case "running": return n("settings:aiFilenameBatch.statusRunning");
		case "cancelling": return n("settings:aiFilenameBatch.statusCancelling");
		case "cancelled": return n("settings:aiFilenameBatch.statusCancelled");
		case "rate_limited": return n("settings:aiFilenameBatch.statusRateLimited");
		case "failed": return n("settings:aiFilenameBatch.statusFailed");
		default: return n("settings:aiFilenameBatch.statusComplete");
	}
}, f = (e) => n(`settings:aiFilenameBatch.errors.${u(e)}`);
export { i as BATCH_KEY, c as batchActive, f as batchErrorText, d as batchStatusText, s as cancelBatch, a as fetchBatch, o as startBatch };

//# debugId=686a5339-1222-4f88-9f80-9d3528b99dab