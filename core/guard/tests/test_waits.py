"""`waits.js` and `kit waits`: a table of faults, and chats at a stand-in of OpenCode. With the real one, a made-up model and
each fault there: by_hand_waits.py."""
import contextlib
import datetime
import io
import json
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import common
from guard import cli
from guard_run import GUARD, NODE

LIMIT = "You've hit your 5-hour limit · resets 3:50am (America/Toronto)"
CLAUDE, QUOTA = {"type": "provider.unknown"}, {"type": "provider.quota"}
HOUR = 3600e3
NOON = 1800000000000  # where a made clock begins


def window(name):
    """OpenCode's type for each of Claude's rate limits, and the window that was refused, as OpenCode hands it on."""
    return {**QUOTA, "response": {"body": json.dumps({"status": "rejected", "rateLimitType": name, "resetsAt": 1792800000})}}


# The last one is the plan's week for one model: the program `claude` calls it "Fable limit" and its reset free; `overage` is the paid one.
PLAN = [window(x) for x in ("five_hour", "seven_day", "seven_day_opus", "seven_day_overage_included")]
P402, Q429, R429 = {**QUOTA, "status": 402}, {**QUOTA, "status": 429}, {"type": "provider.rate-limit", "status": 429}
# Only credit mends these, no window opens them.
CREDIT = ("This request requires more credits. Add credits to continue", "Please add credits", "Credit balance is too low", "Fable 5 requires usage credits.",
          "Usage credits required for 1M context", "Insufficient account funds", "Account invoice is overdue", "Payment required: monthly limit",
          "Insufficient balance or no resource package. Please recharge.")
OUT = ("You're out of extra usage · resets 3am", "You're out of usage credits", "Your org is out of usage · add funds to continue")
# A cap on money, in the words of `claude`, of OpenCode's own tests and of Claude's docs, and made up ones.
CAP = ("You've hit your monthly spend limit.", "You've hit your monthly spend limit · your weekly limit resets 3am", "You've hit your org's monthly usage limit",
       "You've hit your usage limit · contact your admin to increase it", "You've hit your team's shared budget. Switch to another model",
       "Your seat type doesn't include extra usage", "Your group's usage limit is set to $0", "Your usage allocation has been disabled by your admin",
       "Credit limit exceeded.", "Account budget exceeded", "This request exceeds your group's budget. Try again after it resets on November 1 at 00:00 UTC.",
       "Billing hard limit has been reached", "Monthly budget limit reached", "Your project has exceeded its monthly spending cap.",
       "You've hit your overage limit", "You've reached your usage credit limit", "You've hit your 5-hour limit and your spending cap",
       "You've reached your Fable limit. Run /usage-credits to continue or switch models with /model.")
# No money word in them, no list that names them, and no window of the plan either: in doubt it ends.
DOUBT = ("Your prepaid tokens are used up", "Tier maximum reached, upgrade to keep going", "Quota used up, try again in 5 hours", "You've reached your Fable limit.", "You've hit your usage limit · resets Jan 1")
WORDS = (LIMIT, "You've hit your weekly limit · resets Dec 30, 3am", "You've hit your session limit · resets 3am", "You've hit your Opus limit · resets 3am",
         "You've hit your Fable limit · resets 3am", "Claude Code subscription limit reached (seven day).")
TIMES = (None, 30e3, 5 * HOUR)
# What a provider says, and what must happen. The number: how long until a reset, where it names one. A used-up limit is waited
# for only when a window of the plan is proved, by the field or in words with no word about money beside them.
SAYS = [
    *((one, free, x, "limit") for one in (CLAUDE, QUOTA, P402, *PLAN) for free in TIMES for x in WORDS),
    *((one, free, "You've reached your Fable limit.", "limit") for one in PLAN for free in TIMES),
    *((one, 5 * HOUR, x, "limit") for one in PLAN for x in (*OUT, *CAP)),  # the field proves it, and its end is near
    *((one, free, x, want) for one in PLAN for free in (None, 20 * 24 * HOUR) for some, want in ((OUT, "no-credit"), (CAP, "cap")) for x in some),
    *((one, free, x, "no-credit") for one in (CLAUDE, QUOTA, P402, Q429, R429, {"type": "provider.internal", "status": 503}, *PLAN) for free in TIMES for x in CREDIT),
    *((one, free, x, want) for one in (CLAUDE, P402, Q429, R429, {**QUOTA, "response": {"body": "<html>"}}, {**QUOTA, "response": {"body": "null"}}, window("new"), window("overage"))
      for free in TIMES for some, want in ((OUT, "no-credit"), (CAP, "cap")) for x in some),
    *((one, free, x, "cap") for one in (P402, Q429, window("new")) for free in TIMES for x in DOUBT), *((CLAUDE, None, x, "cap") for x in DOUBT[3:]),
    *((window("overage"), free, x, "cap") for free in TIMES for x in (*WORDS, *DOUBT, "API Error: Request rejected (429)")),
    *((QUOTA, free, "API Error: Request rejected (429)", "cap") for free in (5 * HOUR, 20 * 24 * HOUR)), (QUOTA, 30e3, "API Error: Request rejected (429)", "busy"), (PLAN[0], 5 * HOUR, "API Error: Request rejected (429)", "limit"),
    *((P402, free, "Payment required", "no-credit") for free in TIMES),
    ({"type": "provider.budget-limit"}, 5 * HOUR, "Workspace usage limit reached. Model use is paused until the limit resets.", "cap"),
    ({"type": "provider.model-budget-limit"}, None, "You've reached the spend limit for this model. Switch models to keep going.", "cap"),
    # OpenCode's own types for a window of a plan prove it, whatever it recommends beside it
    ({"type": "provider.go-limit"}, None, "OpenCode Go 5 hour usage limit reached. Switch to a free model, or turn on Extra Usage on the Go page in OpenCode Console to keep going.", "limit"),
    ({"type": "provider.free-limit"}, None, "Free usage limit reached. Connect a provider or subscribe to OpenCode Go to keep going, or switch models.", "limit"),
    ({"type": "provider.chatgpt-limit"}, None, "ChatGPT usage limit reached. Check ChatGPT Settings → Usage for details.", "limit"),
    ({"type": "provider.invalid-request", "status": 400}, None, "The thinking budget is too high", ""),
    *((one, None, "This service is disabled for your org", "") for one in (CLAUDE, QUOTA)),  # ends as OpenCode has it: credit mends nothing here
    *((CLAUDE, None, x, "away") for x in (
        "Connection dropped (ECONNRESET)", "Connection refused — a firewall or proxy may be blocking it (ECONNREFUSED)", "Request timed out",
        "No internet route — check your connection or VPN (ENETUNREACH)", "Unable to connect to API (FailedToOpenSocket)", "Unable to connect to API",
        "Unable to connect to API. Check your internet connection", "Couldn't connect through your proxy (ECONNREFUSED)",
        "Request timed out. Check your internet connection and proxy settings", "API Error: Connection lost before a response was produced. Try again.",
        "API Error: The response stalled before a response was produced. Try again.", "API Error: Your computer went to sleep before a response was produced. Try again.",
        "API Error: Connection to the API was lost (EPIPE). This is usually temporary — try again.",
        "Authentication error · This may be a temporary network issue, please try again")),
    *((one, None, x, "busy") for one in (CLAUDE, QUOTA) for x in (
        "Server is temporarily limiting requests (not your usage limit)", "API Error: Request rejected (429) · this may be a temporary capacity issue.")),
    (CLAUDE, None, "API Error: Repeated 529 Overloaded errors. The API is at capacity — this is usually temporary.", "busy"),
    (CLAUDE, None, "API Error: 502. This is a server-side issue, usually temporary — try again in a moment.", "busy"), (CLAUDE, None, "Opus is experiencing high load. Switch to Sonnet.", "busy"),
    *((CLAUDE, None, x, "signed-out") for x in (
        "Login expired · Run `claude auth login` in a terminal", "Not logged in · Run `claude auth login` in a terminal", "OAuth token revoked",
        "Invalid auth token · Fix external auth token", "Authentication required · Sign in again to continue")),
    (CLAUDE, None, "There's an issue with the selected model (x). It may not exist or you may not have access to it.", "model-gone"),
    *((CLAUDE, None, x, "") for x in (
        "Unable to connect to API: SSL certificate has expired", "Unable to connect to API: Self-signed certificate detected", "Unable to connect to API: SSL error (X)",
        "Output blocked by content filtering policy",
        "Your organization has disabled Claude subscription access for Claude Code",
        "Request blocked before it reached Anthropic's API (HTTP 403) · the network this request came from isn't allowed"))]
KINDS = [  # the error as OpenCode hands it over, what it is. The words of Claude are from real chats, or from OpenCode's source
    ({"type": "provider.quota", "message": LIMIT, "retryAfterMs": 0}, "limit"),
    ({"type": "provider.quota", "message": "Claude Code subscription limit reached (five hour)."}, "limit"),
    ({"type": "provider.rate-limit", "message": "x", "retryAfterMs": 7200000}, "limit"),
    ({"type": "provider.rate-limit", "message": "x", "retryAfterMs": 9007199254740991}, "busy"),
    ({**CLAUDE, "message": LIMIT}, "limit"),
    ({"type": "provider.rate-limit", "message": "Too many requests", "status": 429, "retryAfterMs": 30000}, "busy"),
    ({"type": "provider.internal", "message": "Overloaded", "status": 529}, "busy"),
    ({**CLAUDE, "message": "Anthropic is overloaded (529). Claude Code exhausted its retries. Try again shortly."}, "busy"),
    ({"type": "provider.transport", "message": "connect ECONNREFUSED"}, "away"),
    ({**CLAUDE, "message": "API Error: Can't reach the API server — check your internet or DNS (ENOTFOUND)"}, "away"),
    ({**CLAUDE, "message": "claude did not start within 30 seconds"}, "away"),
    ({"type": "provider.auth", "message": "signed out", "status": 401}, "signed-out"),
    ({**CLAUDE, "message": "OAuth session expired. Run `claude auth login` in a terminal"}, "signed-out"),
    ({"type": "provider.quota", "message": "Payment required", "status": 402}, "no-credit"),
    ({"type": "provider.quota", "message": "You exceeded your current quota, please check your plan"}, "no-credit"),
    ({"type": "provider.invalid-request", "status": 400, "message": "Your credit balance is too low to access the Anthropic API."}, "no-credit"),
    ({"type": "provider.invalid-request", "status": 404, "message": "The model `x` does not exist"}, "model-gone"),
    ({**CLAUDE, "message": "The model claude-x is not available on your plan"}, "model-gone"),
    # as OpenCode has it
    ({"type": "provider.invalid-request", "status": 400, "message": "prompt is too long"}, ""),
    ({"type": "provider.transport", "message": "self signed certificate"}, ""),
    ({"type": "provider.content-filter", "message": "x"}, ""), ({"type": "provider.go-access", "message": "x"}, ""),
    *(({**one, "message": says, **({} if free is None else {"retryAfterMs": free})}, want) for one, free, says, want in SAYS),
    ({**R429, "message": "Too many requests", "response": {"body": '{"error":null}'}}, "busy"), ({**CLAUDE, "message": "Claude Code process exited with code 66"}, ""), ({"type": "new"}, ""), ({}, "")]


def hit(says, name=None, free=5 * HOUR):
    """A 429 of `claude`, as OpenCode hands it on: always a quota, with the refused window only where the provider named one."""
    return {**(window(name) if name else QUOTA), "message": says, **({"retryAfterMs": free} if name and free else {})}


def api(type, status, says, body=None, free=None):
    return {"type": f"provider.{type}", "message": says, **({"status": status} if status else {}), **({"retryAfterMs": free} if free else {}),
            **({"response": {"body": json.dumps(body)}} if body else {})}


def codex(more):
    return api("quota", 429, "The usage limit has been reached", {"error": {"type": "usage_limit_reached", "message": "The usage limit has been reached", **more}})


CAPPED = "You have reached your specified workspace API usage limits. You will regain access on 2027-01-01 at 00:00 UTC."
SLOW = "This request would exceed your account's rate limit. Please try again later."
SPENDER = ("individual spend limit", "org's monthly spend limit", "channel's monthly spend limit", "channel's monthly usage limit", "org's monthly usage limit", "team's shared budget")
# Every kind of refusal (429, 402, quota, limit, overloaded) that OpenCode 2.6.6 and `claude` 2.1.317 can hand on: where it is
# made, the error, what must happen. OpenCode: file and line. `claude`: the byte in its program. A form in neither ends, in doubt.
FORMS = [
    # OpenCode, by status and code
    ("provider-error.ts:295", api("quota", 402, "Payment Required"), "no-credit"),
    ("provider-error.ts:103", api("quota", 429, "You exceeded your current quota, please check your plan and billing details."), "no-credit"),
    ("provider-error.ts:104", api("quota", 429, "Request failed", {"error": {"code": "usage_not_included"}}), "cap"),
    ("provider-error.ts:105", api("quota", None, "billing_error: Your credit balance is too low"), "no-credit"),
    ("provider-error.ts:110", api("quota", 402, "Credit limit exceeded.", {"error": {"type": "CreditLimitExceeded"}}), "cap"),
    ("provider-error.ts:295", api("quota", 402, "Upstream request failed: Insufficient account funds"), "no-credit"),
    ("provider-error.ts:295", api("quota", 402, "Upstream request failed: Account invoice is overdue"), "no-credit"),
    ("provider-error.ts:169", api("quota", 429, "Upstream request failed: Account budget exceeded"), "cap"),
    ("provider-error.ts:169", api("quota", 429, "Quota exceeded, try again"), "cap"),
    ("provider-error.ts:169", api("quota", 429, CAPPED), "cap"),
    ("provider-error.ts:169", api("quota", 429, "Insufficient balance or no resource package. Please recharge."), "no-credit"),
    ("provider-error.ts:169", api("quota", 429, "Usage limit reached for 5 hours. Your limit will reset at 2026-10-01 00:00:00"), "limit"),
    ("provider-error.ts:169", api("quota", 429, "Weekly/Monthly Limit Exhausted. Your limit will reset at 2026-10-01 00:00:00"), "cap"),  # which of the two it does not say
    ("provider-error.ts:169", api("quota", 429, "Your GLM Coding Plan package has expired and is temporarily unavailable. You can resume using it after renewing the subscription on the official website."), "cap"),
    ("provider-error.ts:169", api("quota", 429, "Your current subscription plan does not yet include access to glm-5"), "cap"),
    # ChatGPT by its older sign-in: OpenCode's line makes it a quota, the body is as its users have posted it
    *(("provider-error.ts:169", codex(more), want) for more, want in (
        ({"plan_type": "plus", "limit_window_minutes": 300, "resets_in_seconds": 3265}, "limit"), ({"plan_type": "pro", "limit_window_minutes": 10080, "resets_in_seconds": 424434}, "limit"),
        ({"plan_type": "plus", "limit_window_minutes": None, "resets_in_seconds": 3265}, "cap"), ({"plan_type": "plus", "limit_window_minutes": 43200}, "cap"), ({"limit_window_minutes": 300}, "cap"),
        ({"plan_type": "business", "limit_window_minutes": 300, "code": "spend_limit_reached"}, "cap"))),
    # OpenCode's own names
    ("to-session-error.ts:50", api("chatgpt-limit", 429, "ChatGPT usage limit reached. Check ChatGPT Settings → Usage for details."), "limit"),
    ("to-session-error.ts:52", api("chatgpt-workspace-limit", 429, "You've reached the usage limit your ChatGPT workspace admin set for you. Ask them to raise it in the OpenAI Admin Console."), "cap"),
    ("to-session-error.ts:66", api("go-active", 429, "OpenCode Go is active. Switch to an OpenCode Go model to keep going."), ""),
    ("to-session-error.ts:70", api("free-limit", 429, "Free usage limit reached. Connect a provider or subscribe to OpenCode Go to keep going, or switch models."), "limit"),
    ("to-session-error.ts:178", api("model-budget-limit", 429, "You've reached the spend limit for this model. Switch models to keep going."), "cap"),
    ("to-session-error.ts:179", api("budget-limit", 429, "Workspace usage limit reached. Model use is paused until the limit resets."), "cap"),
    *(("to-session-error.ts:187", api("go-limit", 429, f"OpenCode Go {x}usage limit reached. Switch to a free model, or turn on Extra Usage on the Go page in OpenCode Console to keep going."), "limit")
      for x in ("5 hour ", "weekly ", "monthly ", "")),
    ("google-ai-plan.ts:434", api("quota", 402, "This model or feature isn't available on the Google AI Ultra plan. Switch to another Gemini model or use a Gemini API key."), "cap"),
    ("google-ai-plan.ts:456", api("quota", 402, "You've reached your monthly Google AI Ultra allowance in third-party apps. It resets in 5h 18m. Switch to a Gemini API key (https://aistudio.google.com/apikey) or wait for it to reset."), "cap"),
    ("google-ai-plan.ts:470", api("quota", 402, "Your Google account doesn't have an eligible Google AI Ultra plan. Upgrade to Google AI Ultra at https://ai.dev/ultra or use a Gemini API key."), "cap"),
    ("google-ai-plan.ts:433", api("rate-limit", 429, "Google is limiting requests right now. Retrying shortly.", free=15e3), "busy"),
    # only speed, or too full
    *(("provider-error.ts:308", api("rate-limit", 429, x, free=free), "busy") for x, free in (
        ("Too many requests", None), ("Rate limit reached for requests", None), ("The service may be temporarily overloaded, please try again later", None), ("Upstream request failed: Rate limit exceeded.", None),
        ("Tokens per minute limit exceeded - too many tokens processed.", 4e3), ("Token limit reached: too many tokens per minute for this model.", 4e3), ("User 10s request rate limit exhausted (3 of 3).", 4e3),
        ("Too many tokens, please wait before trying again.", None), ("Resource has been exhausted (e.g. check quota).", None),
        ("Rate limit reached for model `x` on tokens per minute (TPM): Limit 12000, Used 11000. Please try again in 15s. Need more tokens? Upgrade to Dev Tier today at https://console.groq.com/settings/billing", 15e3))),
    *(("provider-error.ts:308", api("rate-limit", 429, "Provider returned error", {"error": {"message": "Provider returned error", "metadata": {"raw": raw}}}), want) for raw, want in (
        ("Your project has exceeded its monthly spending cap.", "cap"), ("Slow down, see https://x.test/billing", "busy"))),
    ("provider-error.ts:308", api("rate-limit", 429, "Spending limit exceeded", free=HOUR), "cap"),
    ("provider-error.ts:308", api("rate-limit", 429, "Your requests have exceeded the token rate limit of your current pricing tier. Please retry after 86400 seconds.", free=24 * HOUR), "limit"),
    ("anthropic-messages.ts:1398", api("rate-limit", None, f"rate_limit_error: {SLOW}"), "busy"),
    ("anthropic-messages.ts:1398", api("rate-limit", None, f"rate_limit_error: {CAPPED}"), "cap"),  # a stream has no 429, so OpenCode takes it for speed
    ("anthropic-messages.ts:1398", api("internal", None, "overloaded_error: Overloaded"), "busy"),
    ("provider-error.ts:322", api("internal", 503, "The model is overloaded. Please try again later."), "busy"),
    ("provider-error.ts:328", api("internal", None, "RESOURCE_EXHAUSTED"), "busy"),
    # `claude`: a window of the plan, named in the field, in words, or not at all
    *(("claude 291450123", hit(f"You've hit your {x} limit · resets 3am", name), "limit") for name, x in (
        ("five_hour", "5-hour"), ("seven_day", "weekly"), ("seven_day_opus", "Opus"), ("seven_day_sonnet", "Sonnet"), ("seven_day_overage_included", "Fable"))),
    *(("claude 291457607", hit(f"You've hit your {x}limit · resets 3am", name), want) for x in ("", "usage ") for name, want in (("five_hour", "limit"), (None, "cap"), ("overage", "cap"))),
    ("claude 291451695", hit("You've hit your usage limit · contact your admin to increase it"), "cap"),
    ("claude-agent-error.ts:45", hit("Claude Code subscription limit reached (five hour).", "five_hour"), "limit"),
    ("claude-agent-error.ts:45", hit("Claude Code subscription limit reached (seven day overage included).", "seven_day_overage_included", None), "limit"),
    ("claude-agent-error.ts:45", hit("Claude Code subscription limit reached (overage).", "overage"), "cap"),
    ("claude-agent-error.ts:45", hit("Claude Code subscription limit reached."), "cap"),
    ("claude 283539086", hit("No response requested."), "cap"),
    # `claude`: money
    *(("claude 291452569", hit(f"You've hit your {x} · ask your admin to raise it at claude.ai/admin-settings/usage · your weekly limit resets 3am", name), want)
      for x in SPENDER for name, want in ((None, "cap"), ("overage", "cap"), ("seven_day", "limit"))),
    ("claude 291439197", hit("You've hit your individual usage limit · resets 3am"), "cap"),
    *(("claude 284200975", hit(x), "no-credit") for x in ("You're out of usage credits · resets 3am", "Your org is out of usage · add funds to continue", "Your org is out of usage · contact your admin")),
    *(("claude 284200975", hit(x), "cap") for x in (
        "Your seat type doesn't include usage", "Your seat type doesn't include usage credits", "Your usage allocation has been disabled by your admin · ask your admin for a higher limit",
        "Your group's usage limit is set to $0 · ask your admin for a higher limit")),
    ("claude 284201620", hit("This service is disabled for your org"), ""),
    *(("claude 295056855", hit(f"{x} Switch to another model to continue."), want) for x, want in (
        ("You've reached your Fable limit.", "cap"), ("Opus 4.8 requires usage credits.", "no-credit"), ("You've hit your team's shared budget.", "cap"), ("You've hit your monthly spend limit.", "cap"))),
    ("claude 295035320", hit("API Error: Usage credits required for 1M context · turn them on at claude.ai/settings/usage, or use --model to switch to standard context"), "no-credit"),
    ("claude 295012723", {**CLAUDE, "message": "Credit balance is too low"}, "no-credit"),
    # `claude`: the API's own words behind its head, or alone
    *(("claude 295035868", hit(f"API Error: Request rejected (429){x}"), want) for x, want in (
        ("", "busy"), (" · this may be a temporary capacity issue. If it persists, check https://status.claude.com.", "busy"), (f" · {SLOW}", "busy"),
        (" · This request would exceed your organization's rate limit of 30,000 input tokens per minute (org: x). For details, refer to: https://docs.claude.com/en/api/rate-limits.", "busy"),
        (f" · {CAPPED}", "cap"), (" · Error", "cap"))),
    ("claude 295035868", {**CLAUDE, "message": f"API Error: Request rejected (429) · {CAPPED}"}, "cap"),
    *(("claude 295018014", hit(f"API Error: Server is temporarily limiting requests (not your usage limit) · {x}"), want) for x, want in (
        ("this may be a temporary capacity issue.", "busy"), (SLOW, "busy"), ("Error", "busy"), (CAPPED, "cap"))),  # behind a gateway it says so of a cap too
    ("claude 295035750", hit(SLOW), "busy"), ("claude 295035750", hit("Error"), "cap"), ("claude 295035750", hit("Extra usage is required for long context requests."), "cap"),
    *(("claude 295017700", hit(f"{x} is experiencing high load{y}"), "busy") for x in ("Opus", "Fable") for y in (". Switch to Sonnet.", ", please use /model to switch to Sonnet")),
    ("claude 296110965", hit("This model is paused for now"), "cap"),  # the server's own words about one model, whatever they say
    *(("claude-agent-error.ts:39", {**CLAUDE, "message": f"{x} Claude Code exhausted its retries. Try again shortly."}, "busy") for x in ("Anthropic is overloaded (529).", "Anthropic returned HTTP 503.")),
    ("claude 295046759", {**CLAUDE, "message": "API Error: Repeated 529 Overloaded errors. The API is at capacity — this is usually temporary. Try again in a moment."}, "busy"),
    ("claude 295047001", {**CLAUDE, "message": "API Error: 503 upstream. This is a server-side issue, usually temporary — try again in a moment."}, "busy"),
    # `claude`: a model that is switched off, a question about credit that nobody answered, a stream without a status
    ("claude 302705461", hit("Fable 5 is currently unavailable. Learn more: https://x.test/y"), "cap"),
    ("claude 302673454", {**CLAUDE, "message": "Fable limit reached · continuing on Fable 5 uses usage credits, and the prompt to confirm went unanswered — nothing was sent"}, "cap"),
    ("claude 295048428", {**CLAUDE, "message": f"API Error: {SLOW}"}, "busy"),
    # the gateway inside `claude`
    *(("claude 313865745", api("quota", 429, x, {"error": {"type": "billing_error"}}, 10 * HOUR), "cap") for x in ("spend limit reached (daily; resets 2026-08-08 00:00 UTC)", "spend limit unavailable")),
    ("claude 313770091", api("rate-limit", 429, "upstream rate limit exceeded"), "busy"),
    ("provider-error.ts:308", api("rate-limit", 429, "Too many tokens per day, please wait before trying again."), "busy"),
    ("to-session-error.ts:59", api("go-access", 403, "x"), ""),
    # a quota in a stream: without a 429 OpenCode takes "try again" and "unavailable" for a fault of the server
    *(("provider-error.ts:327", api("internal", None, x), "cap") for x in ("Quota exceeded, try again", "Your GLM Coding Plan package has expired and is temporarily unavailable.",
        "Your current subscription plan does not yet include access to glm-5, try again later")),
    # made up: each holds one condition of waits.js that no form above holds alone
    ("made up", api("quota", 402, "Rate limit reached"), "cap"), ("made up", api("quota", 429, "The upstream is at capacity"), "cap"),
    ("made up", api("quota", 429, "Request failed", {"error": {"type": "usage_not_included", "plan_type": "plus", "limit_window_minutes": 300}}), "cap"),
    ("made up", hit("API Error: Server is temporarily limiting requests (not your usage limit) · Refused\nThe workspace is at its usage limit"), "cap"),
    *(("made up", api("rate-limit", 429, f"Slow down, see {x}/billing"), "busy") for x in ("http://localhost:4000", "x.test")),
]


# Chats at the hook, on a clock where a minute is 20 ms. `do`: what a chat meets, one after the other in one turn. `rare`: these chats are at a
# second copy of the plug-in, which looks only so often. `stall`: the machine stands still. `made`: a clock that begins there and moves only from one timer to the next.
RUN = """import { existsSync, readFileSync, readdirSync, writeFileSync } from "node:fs"
const { plugin, kind, reset } = await import(process.argv[2]), root = process.argv[3], { kinds, chats, dir, sleep, rare, stall, made } = JSON.parse(readFileSync(0, "utf8"))
const ends = {}, files = () => existsSync(dir) ? readdirSync(dir).sort() : []
if (made) {
  let now = made, n = 0
  const due = [], step = () => { // once all that the last timer set off has run
    const [next] = due.sort((a, b) => a.at - b.at || a.n - b.n).splice(0, 1)
    if (next) { now = Math.max(now, next.at); next.f(); setImmediate(step) }
  }
  Date.now = () => now
  globalThis.setTimeout = (f, ms) => { due.push({ f, at: now + ms, n: n++ }) }
  if (stall) setTimeout(() => { now += stall.ms }, stall.at)
  setImmediate(step)
}
const copy = async (look) => {
  const hooks = {}
  await plugin({ root: root === "none" ? "" : root, minute: 20, apart: 150, look }).setup({ session: {
    hook: async (name, f) => { hooks[name] = f }, ...(chats.ses_old_opencode ? {} : { wait: ({ sessionID }) => new Promise((r) => { ends[sessionID] = r }) }) } })
  return hooks
}
const often = await copy(10), seldom = rare && await copy(rare.look), at = (id) => rare?.chats.includes(id) ? seldom : often
if (sleep) setTimeout(() => { const real = Date.now; Date.now = () => real() + sleep.ms }, sleep.at) // the machine sleeps: no timer runs, the clock does
const t0 = Date.now(), out = await Promise.all(Object.entries(chats).map(async ([sessionID, all]) => {
  const said = [], hooks = at(sessionID)
  await hooks["experimental.model.resolve"]({ sessionID, kind: "primary" })
  for (const [i, c] of all.entries()) {
    const at = Date.now(), e = { sessionID, attempt: c.attempt ?? i + 2, model: c.none ? undefined : { providerID: c.to ?? "p", id: "m" }, error: c.error, decision: c.own ?? { retry: false } }
    if (c.stop) setTimeout(() => ends[sessionID](), c.stop)
    if (c.go) setTimeout(() => writeFileSync(`${dir}/${sessionID}.go`, ""), c.go)
    await hooks.retry(e)
    said.push({ ...e.decision, held: Date.now() - at, at: Date.now() - t0, rec: files().includes(sessionID + ".json") ? JSON.parse(readFileSync(`${dir}/${sessionID}.json`)) : null })
    if (e.decision.retry) await hooks["experimental.model.resolve"]({ sessionID, kind: "primary" })
  }
  return [sessionID, said]
}))
const left = files()
for (const id of Object.keys(chats)) await at(id)["experimental.model.resolve"]({ sessionID: id, kind: "title" })
const titled = files()
for (const id of Object.keys(chats)) await at(id)["experimental.model.resolve"]({ sessionID: id, kind: "primary" })
console.log(JSON.stringify({ kinds: kinds.map(kind), chats: Object.fromEntries(out), left, titled, after: files(),
  reset: [[{ message: "x Resets at 1970-01-02T00:00:00.000Z." }, 1], [{ message: "x Resets at 2100-01-01T00:00:00.000Z." }, 1],
    ...[6e8, 45 * 864e5, 9007199254740991, -1, NaN, "9"].map((retryAfterMs) => [{ retryAfterMs }, 1])].map(([e, now]) => reset(e, now)),
  inBody: [60, 45 * 86400, null, "9"].map((resets_in_seconds) => reset({ response: { body: JSON.stringify({ error: { resets_in_seconds } }) } }, 1)) }))"""
WALL = {"error": {"type": "provider.quota", "message": LIMIT, "retryAfterMs": 300}}
BUSY = {"type": "provider.internal", "message": "Overloaded", "status": 529}
OWN = {"retry": True, "delay": 7}
HANGS = 300  # seconds: eight chats took 37 on a full machine


@unittest.skipUnless(NODE, "needs node")
class Waits(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        (self.root / ".git").mkdir()
        (self.root / "run.mjs").write_text(RUN, encoding="utf-8")
        self.dir = self.root / ".work/kit/waits"

    def at(self, chats, kinds=(), says="", root=None, **how):
        done = subprocess.run([NODE, str(self.root / "run.mjs"), (GUARD / "waits.js").as_uri(), root or str(self.root)], input=json.dumps(
            {"kinds": kinds, "chats": chats, "dir": self.dir.as_posix(), **how}), capture_output=True, text=True, encoding="utf-8", timeout=HANGS, cwd=self.root)
        self.assertEqual((done.returncode, says in done.stderr, bool(done.stderr)), (0, True, bool(says)), done.stderr)
        return json.loads(done.stdout)

    def one_after_the_other(self, said, start):
        """No two at once, and none before its own place in the line, which begins at `start`. Late is no fault: that is the machine's."""
        went = sorted((one["rec"]["until"], chat) for chat, (one,) in said["chats"].items())  # as each wrote it down when it went
        self.assertEqual([(a, b) for a, b in zip(went, went[1:]) if b[0] - a[0] < 150], [], went)
        early = {chat: one["at"] - start for chat, (one,) in said["chats"].items() if one["at"] < start + 150 * int(chat[4:]) - 5}
        self.assertEqual(early, {}, "it took the place of another")

    def test_each_fault_is_told_from_the_others(self):
        said = self.at({}, [error for error, _ in KINDS])
        for (error, want), got in zip(KINDS, said["kinds"]):
            with self.subTest(error=error):
                self.assertEqual(got, want)
        for (where, error, want), got in zip(FORMS, self.at({}, [error for _, error, _ in FORMS])["kinds"], strict=True):
            with self.subTest(where, error=error):
                self.assertEqual(got, want)
        self.assertEqual(said["reset"], [86400000, 0, 600000001, *[0] * 5], "in words, too far in words, a week less an hour, and what no reset can be")
        self.assertEqual(said["inBody"], [60001, 0, 0, 0])

    def test_a_long_answer_holds_nobody_up(self):
        long = api("rate-limit", 429, "x", "a.b-" * 40000)  # over 20 s when each part of the run was looked at anew
        t0 = time.monotonic()
        self.assertEqual(self.at({}, [long])["kinds"], ["busy"])
        self.assertLess(time.monotonic() - t0, 5)

    def test_eight_wait_for_one_reset_and_go_on_one_after_the_other(self):
        for i in range(9):  # chats that went on after an earlier limit hold nobody up
            common.write(self.dir / f"ses_old{i}.json", {"chat": f"ses_old{i}", "provider": "p", "case": "limit", "since": 1, "until": 2})
            common.write(self.dir / f"ses_other{i}.json", {"chat": f"ses_other{i}", "provider": "q", "case": "limit", "since": 1, "until": 9e15})
        wall = {"error": {**WALL["error"], "retryAfterMs": 1500}}  # longer than a full machine takes to write eight files
        said = self.at({f"ses_{i}": [wall] for i in range(8)})
        ends = sorted(one["at"] for (one,) in said["chats"].values())
        self.assertEqual({(one["retry"], one["delay"], one["rec"]["case"]) for (one,) in said["chats"].values()}, {(True, 0, "limit")})
        self.assertTrue(all(at >= 1500 + 150 * i - 5 for i, at in enumerate(ends)), ends)  # none before its turn, however full the machine is
        self.one_after_the_other(said, 1500)
        self.assertEqual((len(said["left"]), len(said["titled"]), len(said["after"])), (26, 26, 18))  # the next turn's first call clears the record

    def test_a_machine_that_slept_over_the_reset_lets_them_go_one_after_the_other_too(self):
        wall, sleep = {"error": {**WALL["error"], "retryAfterMs": HOUR / 2}}, {"at": 1500, "ms": HOUR}  # still shut when it falls asleep, however long the machine takes until then
        said = self.at({f"ses_{i}": [wall] for i in range(8)}, sleep=sleep)
        ends = sorted((one["at"], chat) for chat, (one,) in said["chats"].items())
        self.assertTrue(all(one["retry"] for (one,) in said["chats"].values()))
        self.assertTrue(all(at >= sleep["at"] + HOUR + 150 * (i + 1) - 5 for i, (at, _) in enumerate(ends)), ends)
        self.one_after_the_other(said, sleep["at"] + HOUR + 150)

    def test_a_full_machine_lets_no_two_go_at_once(self):
        """What a full machine does by chance, made on purpose."""
        chats = [f"ses_{i}" for i in range(8)]
        for name, wall, start, how in (
                ("their ends pass while they count", 3000, 1500 + HOUR + 150, {"sleep": {"at": 1500, "ms": HOUR}, "stall": {"at": 1505, "ms": 400}}),
                ("half of them wake up late", 3000, 1500 + HOUR + 150, {"sleep": {"at": 1500, "ms": HOUR}, "rare": {"chats": chats[:4], "look": 400}}),
                ("it stands still while several get due", 1000, 1000, {"stall": {"at": 900, "ms": 600}})):
            with self.subTest(name):
                self.one_after_the_other(self.at({x: [{"error": {**WALL["error"], "retryAfterMs": wall}}] for x in chats}, made=NOON, **how), start)

    def test_one_chat_at_each_kind(self):
        """What the hook answers, how long it held the turn (at least, below), and what stands in the record."""
        no = {"type": "provider.auth", "message": "signed out"}
        soon = datetime.datetime.fromtimestamp(NOON / 1000 + 60, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        for name, meets, want in (
                ("a short outage: OpenCode's own gaps, then growing ones", [{"error": BUSY, "own": OWN, "attempt": n} for n in (2, 5, 6, 8)],
                 [(OWN, 0, 40), (OWN, 0, 40), (0, 40, 400), (0, 200, 900)]),
                ("one OpenCode would not try again itself", [{"error": BUSY}], [(0, 8, 300)]),
                ("a provider that names its time is not asked before", [{"error": {**BUSY, "type": "provider.rate-limit", "retryAfterMs": 400}, "attempt": 6}], [(0, 400, 900)]),
                ("no way to it", [{"error": {"type": "provider.transport", "message": "ECONNREFUSED"}, "own": OWN, "attempt": n} for n in (2, 4)],
                 [(0, 20, 400), (0, 100, 600)]),
                ("no network at all: OpenCode asks each half minute", [{"error": {"type": "provider.transport", "message": "Can't reach x. Check the network connection. (y)"}, "own": OWN}],
                 [(OWN, 0, 40)]),
                ("a limit that says its end only in words", [{"error": {**CLAUDE, "message": f"{LIMIT} Resets at {soon}."}, "go": 500}], [(0, 500, 1600)]),
                ("the limit still stands at its end", [{"error": {**WALL["error"], "retryAfterMs": 0}, "attempt": 8}], [(0, 500, 1600)]),
                ("busy, with an end that cannot be", [{"error": {**BUSY, "retryAfterMs": 9007199254740991}, "attempt": 6}], [(0, 40, 400)]),
                ("a limit with one", [{"error": {**WALL["error"], "retryAfterMs": 9007199254740991}}], [(0, 200, 900)]),
                ("let go before its time", [{"error": {**WALL["error"], "retryAfterMs": 9e6}, "go": 100}], [(0, 100, 900)]),
                ("stopped", [{"error": {**WALL["error"], "retryAfterMs": 9e6}, "stop": 100}], [(None, 100, 900)]),
                ("signed out", [{"error": no, "own": OWN}], [(None, 0, 40)]),
                ("unknown", [{"error": {"type": "new"}, "own": OWN}, {"error": {"type": "new"}}], [(OWN, 0, 40), (None, 0, 40)])):
            with self.subTest(name):
                whole = self.at({"ses_1": meets}, made=NOON)  # the limits below are of the program, not of a full machine
                said = whole["chats"]["ses_1"]
                self.assertNotIn("ses_1.go", whole["left"])
                for one, (answer, least, most) in zip(said, want, strict=True):
                    self.assertEqual({k: one[k] for k in ("retry", "delay") if k in one},
                                     {"retry": False} if answer is None else {"retry": True, "delay": 0} if answer == 0 else answer)
                    self.assertTrue(least <= one["held"] < most, one)
                self.assertEqual([bool(one["rec"]) for one in said], [name not in ("stopped", "unknown")] * len(said))
                if name.startswith("a short"):
                    self.assertEqual(len({one["rec"]["since"] for one in said}), 1)

    def test_a_restart_forgets_nobody_and_an_old_go_lets_nobody_go(self):
        common.write(self.dir / "ses_1.json", {"chat": "ses_1", "provider": "p", "case": "limit", "since": 5, "until": time.time() * 1000 - 60e3})
        common.write(self.dir / "ses_1.go", "")
        said = self.at({"ses_1": [WALL]})
        (one,) = said["chats"]["ses_1"]
        self.assertEqual((one["rec"]["since"], said["left"]), (5, ["ses_1.json"]))
        self.assertGreaterEqual(one["held"], 300)

    def test_a_file_left_by_a_turn_that_ended_is_no_wait_after_a_restart(self):
        now = time.time() * 1000
        common.write(self.dir / "ses_1.json", {"chat": "ses_1", "provider": "p", "case": "limit", "since": now - 3 * 24 * HOUR, "until": now - 2 * 24 * HOUR})
        said = self.at({"ses_1": [WALL]})
        self.assertGreaterEqual(said["chats"]["ses_1"][0]["rec"]["since"], int(now))
        self.assertEqual(said["left"], ["ses_1.json"])

    def test_a_fault_of_its_own_leaves_the_turn_as_opencode_has_it(self):
        for name, chats, says in (("no `session.wait`", {"ses_old_opencode": [{**WALL, "own": OWN}]}, "[waits] "), ("no model", {"ses_1": [{**WALL, "own": OWN, "none": True}]}, "[waits] "),
                                  ("no error", {"ses_1": [{"own": OWN}]}, "[waits] "), ("no repository", {"ses_1": [{**WALL, "own": OWN}]}, "")):
            with self.subTest(name):
                ((one,),) = self.at(chats, says=says, root="none" if name == "no repository" else None)["chats"].values()
                self.assertEqual(({k: one[k] for k in OWN}, one["rec"]), (OWN, None))

    def test_no_folder_for_the_record_and_it_waits_all_the_same(self):
        (self.root / ".work").write_text("")
        (one,) = self.at({"ses_1": [WALL]}, says="[waits] ")["chats"]["ses_1"]
        self.assertTrue(one["retry"] and one["held"] >= 300, one)

    def test_who_waits_and_who_ended(self):
        now, chat = time.time() * 1000, {"busy": True, "failed": None, "closed": False, "title": "builder x"}
        rec = {"provider": "claude-agent", "model": "opus", "case": "limit", "says": "hit\nit", "since": now, "until": now + 9e5}
        ended = {**chat, "busy": False, "failed": "x"}
        for sid, r, s in (("ses_1", {}, chat), ("ses_2", {"until": now + 9e4}, chat), ("ses_asks", {"until": now - 1}, chat),
                          ("ses_done", {}, {**chat, "busy": False}), ("ses_out", {"case": "signed-out"}, ended),
                          ("ses_cap", {"case": "cap", "until": None}, ended), ("ses_empty", {"case": "no-credit", "until": None}, ended),
                          ("ses_gone", {"case": "model-gone", "until": None}, ended), ("ses_late", {"case": "busy"}, ended),
                          ("ses_shut", {}, {**ended, "closed": True}), ("ses_other", {}, None)):
            common.write(self.dir / f"{sid}.json", {**rec, "chat": sid, **r})
            chats = [*(chats if sid != "ses_1" else []), *([{"id": sid, **s}] if s else [])]

        def kit(*argv):
            with mock.patch.object(common, "work", lambda: self.root / ".work"), contextlib.redirect_stdout(io.StringIO()) as out, \
                    mock.patch.object(common, "engine", lambda: mock.Mock(sessions=lambda: chats)):
                cli.main(["waits", *argv])
            return out.getvalue()
        for i, bad in enumerate(({"until": 9007199254740991}, {"until": now + 20 * 24 * HOUR}, {"until": "soon"}, {"since": None}, {"case": "new"})):
            common.write(self.dir / f"ses_bad{i}.json", {**rec, "chat": f"ses_bad{i}", **bad})
            chats.append({"id": f"ses_bad{i}", **chat})
        common.write(self.dir / "ses_bad_list.json", [])
        chats.append({"id": "ses_bad_list", **chat})
        with contextlib.redirect_stderr(io.StringIO()) as err:
            said = kit()
        self.assertEqual(err.getvalue().count("is left out"), 6, err.getvalue())
        self.assertRegex(said, r"\AWAITS 2 for claude-agent until [^:]*\d\d:\d\d: the limit is used up\. It said: hit it\n  .*ses_2 .*\n  .*ses_1 .*\nENDED ")
        self.assertEqual([x.split()[1] for x in said.splitlines() if x.startswith("ENDED")], ["ses_cap", "ses_empty", "ses_gone", "ses_late", "ses_out"])
        for step in ("to do: raise the cap at claude-agent or wait for its reset,", "to do: add credit at claude-agent,", "opus is no longer there", "/models, then write `go on`", "`claude auth login`", "kit waits go"):
            self.assertIn(step, said)
        for argv in (("go", "ses_out"), ("stop",), ("go", "a", "b")):
            with self.assertRaises(common.Refused):
                kit(*argv)
        self.assertEqual((kit("go", "ses_1"), kit("go")), ("GO 1\n", "GO 2\n"))
        self.assertEqual(sorted(p.name for p in self.dir.glob("*.go")), ["ses_1.go", "ses_2.go"])


if __name__ == "__main__":
    unittest.main()
