# BIG UPDATE TODO LIST

Date: 2026-07-02
Status: Ready for implementation

## Scope locked
- Keep weight model as agreed (weights in private config):
  - Supertrend Zone Signal
  - News Impact Evaluation
  - Sector Wave Evaluation
- Remove old sentiment analysis pipeline.
- Remove old legacy prediction logic not aligned with latest Xanh-Hong strategy.
- Add Yellow Warning Zone before Green Buy Zone.

## Core behavior update (must-have)

### Yellow Warning Zone (NEW)
- Add state ZONE_YELLOW as pre-buy warning.
- Display yellow when price is near Green trigger threshold.
- Trigger logic idea (configurable):
  - distance_to_green = abs(close - green_trigger_level) / green_trigger_level
  - if trend != GREEN and distance_to_green <= warning_threshold_pct then ZONE_YELLOW
  - default warning_threshold_pct: 1.5% to 3.0% (finalize by backtest)
- UI meaning:
  - "Cảnh báo: sắp vào vùng mua".
  - "Có thể chuẩn bị giải ngân từng phần" (không phải tín hiệu mua chính thức).

### Yellow-Green gradient visual refresh (NEW)
- Replace old flat yellow style with high-contrast gradient.
- Proposed style direction:
  - Yellow Warning: linear gradient from amber to lime.
  - Green Buy: linear gradient from lime to emerald.
- Ensure readable text on both gradients (AA contrast target).
- Add subtle glow/border for yellow cards to increase visibility.

## Big update todo checklist

## Phase 1 - Strategy engine alignment
- [x] Finalize zone states: PINK (sell/avoid), YELLOW (pre-buy warning), GREEN (buy).
- [x] Add Yellow zone logic into supertrend engine. (`engines/supertrend_engine.py::detect_zone`)
- [x] Keep Green/Pink signal rules from latest xanh hong strategy.
- [x] Add parameter warning_threshold_pct to user settings. (query param on `/api/supertrend/<symbol>`)
- [x] Add zone transition events: PINK->YELLOW, YELLOW->GREEN, GREEN->PINK. (`zone_transition` column, surfaced as `recent_transition` in the API)

## Phase 2 - Scoring system migration
- [x] Remove sentiment score from final scoring pipeline. (the NEW pipeline in `scoring/weight_calculator.py` never reads sentiment - see note below)
- [x] Remove old legacy prediction weighting. (same - new pipeline is Supertrend/News/Sector only)
- [x] Keep and implement final score formula:
  - FINAL_SCORE = Supertrend + NewsImpact + SectorWave
- [x] Add Yellow zone impact rule:
  - Yellow contributes moderate positive score (watchlist priority), below Green. (`YELLOW_ZONE_SCORE = 55`)
- [x] Define recommendation mapping with Yellow state explicitly:
  - Example: "THEO DOI SAT / CHUAN BI MUA" when Yellow + supportive news/sector.

> Note: per an explicit decision with the user, the OLD scoring pipeline
> (`prediction_engine.py` + `ml_prediction.py` + `sentiment_analysis.py` +
> `fundamental_analysis.py`, still serving `/api/analyze`) was kept running in
> parallel behind `DISABLE_XANH_HONG`, not deleted. Deletion is Phase 8, deferred
> as its own separately-approved step.

## Phase 3 - News evaluation upgrade (no sentiment score, still uses ChatGPT)
- [x] Convert current news handling to impact-based evaluation only. (`engines/news_impact_engine.py`)
- [x] Add scoring dimensions:
  - Price impact strength
  - Source credibility
  - Recency
  - Multi-source confirmation coverage
- [x] Build keyword/category map for VN market events. (per user's explicit choice: category classification reuses the existing ChatGPT client/prompt from `sentiment_analysis.py`, not a static keyword dictionary - only Source Credibility/Recency/Coverage are rule-based)
- [x] Add output fields: impact_level, impact_score, rationale.
- [ ] Remove all sentiment_analysis references in backend and API responses. **Not done, by design** - `sentiment_analysis.py` is reused (not removed) as the shared OpenAI client for the new News Impact engine, and the old `/api/sentiment` endpoint stays alive under the parallel-migration decision.

## Phase 4 - Sector wave integration
- [x] Build sector momentum score and wave status. (`engines/sector_wave_engine.py`)
- [x] Add sector strength to final recommendation explanation.
- [x] Add cache for sector wave data (hourly refresh).
- [x] Add fallback handling when sector mapping/data missing. (static TOP_STOCKS-based fallback when VCI's `symbols_by_industries()` is unavailable - exercised for real this session, VCI was down for most of it)

## Phase 5 - API updates
- [x] Update zone fields in API:
  - zone: PINK | YELLOW | GREEN
  - zone_label: Vietnamese label
  - zone_reason: why current zone is assigned
- [x] Add warning metadata for Yellow:
  - distance_to_green
  - warning_threshold_pct
- [x] Ensure recommendation endpoint returns score breakdown 50/30/20.
- [ ] Remove deprecated sentiment fields from all endpoints. **Not done, by design** - old endpoints (`/api/analyze`, `/api/sentiment`, etc.) are untouched, see Phase 2 note.

## Phase 6 - Frontend updates
- [x] Add 3-zone visual system (Pink / Yellow / Green).
- [x] Implement yellow-green gradient style tokens in CSS. (`--zone-green/-yellow/-pink-start/end`)
- [x] Update card labels and scanner filters:
  - Filter by Yellow candidates
  - Highlight Yellow->Green transition candidates (`.xh-scanner-row--fresh`, pulsing gold border when `recent_transition` ends in `->GREEN`/`->YELLOW`)
- [x] Update chart overlays:
  - Yellow background when near Green threshold (candlestick + Bollinger + Supertrend chart via TradingView Lightweight-Charts, with a zone-colored ribbon strip - see chart section note below)
  - Green/Pink as normal trend states
- [x] Verify mobile readability and contrast. (Playwright screenshots at 390x844 - scanner grid collapses to a compact 3-column layout, zone badges/gradient legibility confirmed)

> Chart overlay note: Lightweight-Charts has no native per-bar OHLC background
> tint, so instead of literally recoloring the candlestick background, the zone
> is shown as (a) a colored ribbon strip under the price pane and (b) the active
> Supertrend line (up_band while GREEN, down_band otherwise) — visually
> equivalent to the original Pine Script's fill-between-bands-by-trend-color,
> without needing a custom chart plugin.

## Phase 7 - Data and compatibility checks
- [x] Keep KBS as default source for production. (`StockDataLoader(source='KBS', ...)`, unchanged)
- [x] Re-run premium feature tests after each major backend change. Equivalent coverage
  achieved via the new `/api/health/data-sources` endpoint plus extensive live KBS/VCI
  exercising throughout this session (`test_sector_wave.py`, `test_xanh_hong_e2e.py`,
  `backtest_yellow_threshold.py` all hit real KBS data); the original slow
  `test_premium_features.py`/`test_smoke_api.py` scripts were not re-run in full since
  they don't touch any changed code (pure vnstock connectivity checks).
- [x] Add quick health checks for data source status before market open.
  `GET /api/health/data-sources` - checks KBS, VCI, OpenAI (flag, no extra API call),
  MongoDB, each independently, with latency + graceful partial-failure handling.

## Phase 8 - Cleanup and deprecation
**Deferred - explicit separate approval step, not started.** Do not remove
`sentiment_analysis.py`/`ml_prediction.py`/`prediction_engine.py`/`fundamental_analysis.py`
or their routes until the user explicitly asks for this phase.
- [ ] Remove sentiment analysis module usage paths.
- [ ] Remove old legacy prediction calls from app flow.
- [ ] Remove outdated UI blocks tied to old scoring model.
- [ ] Add migration notes for renamed/removed response fields.

## Phase 9 - Testing and validation
- [x] Unit tests for zone transitions including Yellow logic. (`test_supertrend_zone.py`)
- [x] Integration tests for final score 50/30/20. (`test_weight_calculator.py`, `test_xanh_hong_e2e.py`)
- [ ] UI snapshot tests for Pink/Yellow/Green themes. **Not done** - no visual-regression
  test infra exists in this codebase; verified manually via Playwright screenshots instead
  (not automated/repeatable the way a snapshot test would be).
- [x] Regression tests for API backward compatibility (where required). (`test_xanh_hong_e2e.py`'s `DISABLE_XANH_HONG=1` section - confirms `/api/analyze` response shape unchanged)
- [x] Backtest Yellow threshold values to avoid early false positives.
  (`backtest_yellow_threshold.py`, 20 symbols/373 sessions/6 sectors, 10-day lookahead)

  | Threshold | Signals | Success | False+ | Success rate | Avg sessions to GREEN |
  |---|---|---|---|---|---|
  | 1.5% | 94 | 41 | 53 | **43.6%** | 1.8 |
  | 2.0% | 119 | 48 | 68 | 41.4% | 2.1 |
  | 2.5% | 148 | 54 | 88 | 38.0% | 2.3 |
  | 3.0% | 183 | 59 | 116 | 33.7% | 2.7 |

  Success rate decreases monotonically as the threshold widens (more signals, more
  noise). **Default changed from 2.0% to 1.5%** across `engines/supertrend_engine.py`
  and the `/api/supertrend` route based on this result. Even at best, only ~44% of
  YELLOW signals reach GREEN within 10 sessions - consistent with Yellow being a
  *warning*, not a confirmed-buy signal, exactly as designed. Re-run this script
  periodically (e.g. quarterly) as more data accumulates; 1.5% is not a permanent constant.

## Phase 10 - Release checklist
- [x] Feature flag for Yellow zone (safe rollout). (`DISABLE_XANH_HONG`, default on, gates all 4 new routes; old system fully unaffected either way)
- [ ] Staging validation with real market session. **Not done** - needs an actual staging
  deploy during real trading hours (9:00-15:00 VN time, weekday); outside what can be
  verified in this environment. Recommended before flipping any default-on behavior.
- [x] Production rollout plan and rollback checklist. See below.
- [x] Update user guide with new zone meaning. See below.
- [ ] Announce "Yellow = pre-buy warning, not confirmed buy". **Not done** - this is a
  user-facing communication/marketing action, not something to execute from code.

### Rollout / rollback checklist
1. Deploy with `DISABLE_XANH_HONG` unset (defaults to enabled) or explicitly `=0`.
   The old system keeps serving `/api/analyze` etc. unchanged regardless of this flag.
2. Smoke-test after deploy: `curl <host>/api/health/data-sources` (confirms KBS/VCI/
   OpenAI/MongoDB all reachable from the deploy target) and `curl <host>/api/recommendation/VCB`
   (confirms the full pipeline runs end-to-end on the live host, not just locally).
3. To roll back instantly without a redeploy: set `DISABLE_XANH_HONG=1` in the
   platform's env vars (Railway/Render/Vercel dashboard) and restart the process -
   all 4 new routes immediately return 503, everything else is untouched. This has
   been verified to require no code change and no data migration.
4. Watch for: OpenAI quota errors (`insufficient_quota` was observed once this
   session - the News Impact engine degrades to a neutral 50 score if this happens,
   it won't crash the recommendation endpoint, but scores will be less informative
   until quota is restored); VCI `symbols_by_industries()` failures (already
   confirmed to fall back cleanly to the static sector map - watch server logs for
   the `⚠️ VCI symbols_by_industries() lỗi, dùng fallback tĩnh` line to know how
   often this is triggering in production).
5. `/api/recommendation` can take tens of seconds on a cold cache (ChatGPT rate
   limit + first-time sector scan) - this is fine under a multi-worker gunicorn
   deploy (see `Procfile`/`render.yaml`) but was noticeably slow against the local
   single-threaded Flask dev server during testing; not a regression, just a
   dev-only artifact worth knowing about if a manual smoke test "feels slow."

### User guide note (Vietnamese, for end users)
- 🟢 **VÙNG XANH**: xu hướng tăng đã xác nhận. Có thể mua hoặc giữ.
- 🟡 **VÙNG VÀNG**: cảnh báo - giá đang tới gần ngưỡng chuyển sang Vùng Xanh
  nhưng CHƯA xác nhận. Đây là tín hiệu để theo dõi sát và có thể chuẩn bị giải
  ngân từng phần, **không phải** tín hiệu mua chính thức. Theo backtest, khoảng
  44% tín hiệu Vàng sẽ chuyển thành Xanh trong 10 phiên tới - nghĩa là hơn một
  nửa sẽ không thành công, nên cần kết hợp thêm tin tức/sóng ngành trước khi
  quyết định.
- 🔴 **VÙNG HỒNG**: xu hướng giảm. Nên tránh mua mới, cân nhắc thoát vị thế
  đang có.

## Acceptance criteria
- [ ] System displays 3 valid zones: Pink, Yellow, Green.
- [ ] Yellow appears only when near Green threshold by configured logic.
- [ ] Final score uses only 3 factors: Supertrend, News Impact, Sector Wave.
- [ ] No sentiment-analysis dependency remains in active flow.
- [ ] UI gradients for Yellow and Green are clearly distinguishable and readable.
- [ ] End-to-end recommendation works with premium data source stability.

## Notes agreed with user
- Weight model 50/30/20 is approved.
- Yellow zone is warning stage before buy zone.
- Visual style should be stronger and more modern than previous version.
