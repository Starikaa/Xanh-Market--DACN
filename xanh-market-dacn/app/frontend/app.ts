/* Xanh Story Quality PoC — NotebookLM-style Frontend (TypeScript) */
(() => {
  "use strict";

  // ===================== TYPE DEFINITIONS =====================
  type EvidenceStatus =
    | "SUPPORTED"
    | "CONTRADICTORY"
    | "INSUFFICIENT_EVIDENCE"
    | "NEEDS_REVIEW";

  type FailureCode =
    | "ERR_UNSUPPORTED"
    | "ERR_MISINTERPRETATION"
    | "ERR_INCOMPLETE"
    | "ERR_TONE_MISMATCH"
    | "ERR_TRACEABILITY";

  type RunStatus = "completed" | "EVALUATION_FAILED";

  type SessionState =
    | "DRAFT"
    | "READY"
    | "EVALUATING"
    | "EVALUATED"
    | "EDITED"
    | "RE_EVALUATING";

  type ChecklistStatus =
    | "present"
    | "missing_source_has"
    | "missing_source_lacks"
    | "n/a";

  type SuggestionDecision = "pending" | "accepted" | "edited" | "ignored";
  type SeverityLevel = "low" | "medium" | "high";
  type ActionType =
    | "verify_source"
    | "add_source"
    | "fix_value"
    | "soften"
    | "add_field"
    | "choose_source"
    | "simplify_spec"
    | "remove_claim";

  type TargetType = "claim" | "checklist" | "tone" | "technical_term";
  type Theme = "light" | "dark";
  type AuthMode = "login" | "register";
  type InspectMode = "detail" | "suggestion";
  type EditorMode = "edit" | "review";
  type RightViewMode = "pre" | "loading" | "results";
  type StudioTab = "overview" | "inspect";
  type ExportFormat = "json" | "xlsx" | "xlsx_summary";
  type ViewId = "view-auth" | "view-dashboard" | "view-workspace";

  interface User {
    user_id: string;
    username: string;
    display_name: string;
  }

  interface AuthResponse extends User {
    token: string;
  }

  interface ProductTypeOption {
    product_type: string;
    display_name: string;
  }

  interface BenchmarkSample {
    sample_id: string;
    case_id?: string;
    title: string;
    product_type: string;
  }

  interface EvidenceRecord {
    source_id: string;
    record_id: string;
    text: string;
    meta?: Record<string, unknown>;
  }

  interface EvidenceSource {
    source_id: string;
    filename: string;
    file_type: string;
    sha256_hash?: string;
    record_count: number;
    records: EvidenceRecord[];
    created_at?: string;
  }

  interface EditingMetrics {
    edit_ratio: number;
    word_edit_distance: number;
    initial_word_count: number;
    edited_word_count: number;
    words_added: number;
    words_deleted: number;
    words_substituted: number;
    active_review_seconds: number;
    unchanged: boolean;
  }

  interface ArticleVersion {
    version: number;
    text: string;
    sha256_hash: string;
    editing_metrics: EditingMetrics | null;
    created_at: string;
  }

  interface Anchor {
    source_id: string;
    record_id: string;
    excerpt: string;
    valid?: boolean | null;
    match_score?: number | null;
  }

  interface Suggestion {
    action_type: ActionType;
    title: string;
    text: string | null;
    grounded_in: Anchor[];
    limit_note: string;
    requires_confirmation: boolean;
    user_decision: SuggestionDecision;
    applied_text: string | null;
  }

  interface Claim {
    claim_id: string;
    text: string;
    span: [number, number];
    evidence_status: EvidenceStatus;
    reason: string;
    failure_codes: FailureCode[];
    evidence_anchors: Anchor[];
    suggestion: Suggestion | null;
    verified_by: "deterministic_rule" | "llm_judge" | "empty_evidence";
  }

  interface ChecklistItem {
    field_id: string;
    label: string;
    required: boolean;
    status: ChecklistStatus;
    note: string;
    evidence_anchor: Anchor | null;
    suggestion: Suggestion | null;
  }

  interface MediaReminder {
    needed: boolean;
    reason: string;
    detected_specs: string[];
  }

  interface ToneWarning {
    warning_id: string;
    rule_id: string;
    excerpt: string;
    span: [number, number] | null;
    severity: SeverityLevel;
    reason: string;
    source: "rule" | "llm_rubric";
    needs_human_review: boolean;
    is_legal_conclusion: boolean;
    suggestion: Suggestion | null;
  }

  interface TechnicalTermNote {
    note_id: string;
    term: string;
    excerpt: string;
    plain_explanation: string;
    grounded_in: Anchor[];
    limit_note: string;
    user_decision: SuggestionDecision;
    applied_text: string | null;
  }

  interface DimensionSummary {
    d1_supported_rate: number;
    d1_supported_count: number;
    d1_contradictory_count: number;
    d1_insufficient_count: number;
    d1_needs_review_count: number;
    d2_present_rate: number;
    d2_missing_source_has_count: number;
    d2_missing_source_lacks_count: number;
    d3_warning_count: number;
    d3_high_severity_count: number;
    d4_valid_anchor_rate: number;
    d4_technical_term_count: number;
    experimental_q_raw: number | null;
    needs_review: boolean;
    needs_review_reasons: string[];
  }

  interface TokenUsage {
    prompt_tokens: number;
    completion_tokens: number;
    total_tokens: number;
  }

  interface Evaluation {
    schema_version: string;
    case_id: string;
    session_id: string;
    evaluation_id: string;
    article_version: number;
    product_type: string;
    article_text: string;
    article_hash: string;
    evidence_hash: string;
    rubric_version: string;
    prompt_versions: Record<string, string>;
    model: string;
    quant: string;
    claims: Claim[];
    completeness: ChecklistItem[];
    media_reminder: MediaReminder | null;
    tone_warnings: ToneWarning[];
    technical_notes: TechnicalTermNote[];
    summary: DimensionSummary | null;
    editing: EditingMetrics | null;
    latency_s: number;
    token_usage: TokenUsage;
    cost_usd: number | null;
    run_status: RunStatus;
    error_message: string | null;
    created_at: string;
  }

  interface ArticleBase {
    article_id: string;
    user_id: string;
    case_id: string;
    session_id: string;
    title: string;
    product_type: string;
    session_state: SessionState;
    current_version: number;
    created_at: string;
    updated_at: string;
  }

  interface ArticleListItem extends ArticleBase {
    source_count: number;
    evaluation_count: number;
  }

  interface ArticleDetail extends ArticleBase {
    versions: ArticleVersion[];
    sources: EvidenceSource[];
    evaluations: Evaluation[];
  }

  interface EditSaveResponse {
    created_new_version: boolean;
    version: number;
    message: string;
    editing_metrics: EditingMetrics;
  }

  interface ApiOptions {
    method?: string;
    headers?: Record<string, string>;
    json?: unknown;
    body?: BodyInit;
    rawResponse?: boolean;
  }

  interface AppState {
    token: string | null;
    user: User | null;
    authMode: AuthMode;
    productTypes: ProductTypeOption[];
    samples: BenchmarkSample[];
    articles: ArticleListItem[];
    currentArticle: ArticleDetail | null;
    currentEvaluation: Evaluation | null;
    workingText: string;
    selectedClaimId: string | null;
    inspectMode: InspectMode | null;
    currentStep: number;
    maxCompletedStep: number;
    // Active Review Timer (active_review_seconds - Section 5.7.2)
    timerRunning: boolean;
    timerAccumulatedMs: number;
    timerStartedAt: number | null;
    timerInterval: ReturnType<typeof setInterval> | null;
  }

  // ===================== STATE & DOM HELPERS =====================
  const state: AppState = {
    token: localStorage.getItem("aqp_token") || null,
    user: null,
    authMode: "login",
    productTypes: [],
    samples: [],
    articles: [],
    currentArticle: null,
    currentEvaluation: null,
    workingText: "",
    selectedClaimId: null,
    inspectMode: null,
    currentStep: 1,
    maxCompletedStep: 1,
    timerRunning: false,
    timerAccumulatedMs: 0,
    timerStartedAt: null,
    timerInterval: null,
  };

  function $<T extends HTMLElement = HTMLElement>(id: string): T {
    const el = document.getElementById(id);
    if (!el) {
      throw new Error(`Không tìm thấy phần tử DOM #${id}`);
    }
    return el as T;
  }

  function $opt<T extends HTMLElement = HTMLElement>(id: string): T | null {
    return document.getElementById(id) as T | null;
  }

  function getErrorMessage(err: unknown): string {
    return err instanceof Error ? err.message : String(err);
  }

  // ===================== UTILITIES =====================
  function escHtml(str: unknown): string {
    return String(str ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  }

  function formatDate(iso: string | null | undefined): string {
    if (!iso) return "";
    const d = new Date(iso);
    return d.toLocaleDateString("vi-VN", {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
    });
  }

  function formatDuration(sec: number): string {
    const s = Math.max(0, Math.floor(sec));
    const mm = String(Math.floor(s / 60)).padStart(2, "0");
    const ss = String(s % 60).padStart(2, "0");
    return `${mm}:${ss}`;
  }

  function toast(message: string, isError = false): void {
    const el = document.createElement("div");
    el.className = `toast ${isError ? "error" : ""}`;
    el.textContent = message;
    $("toast-container").appendChild(el);
    setTimeout(() => el.remove(), 4200);
  }

  function sessionStateLabel(st: SessionState | string): string {
    const map: Record<string, string> = {
      DRAFT: "Bản nháp",
      READY: "Sẵn sàng",
      EVALUATING: "Đang đánh giá",
      EVALUATED: "Đã đánh giá",
      EDITED: "Đã hiệu đính",
      RE_EVALUATING: "Đang đánh giá lại",
    };
    return map[st] || st;
  }

  function failureCodeLabel(code: FailureCode | string): string {
    const map: Record<string, string> = {
      ERR_MISINTERPRETATION: "Sai lệch so với nguồn",
      ERR_UNSUPPORTED: "Chưa có bằng chứng",
      ERR_INCOMPLETE: "Thiếu thông tin cốt lõi",
      ERR_TONE_MISMATCH: "Văn phong chưa phù hợp",
      ERR_TRACEABILITY: "Chưa truy vết được nguồn",
    };
    return map[code] || code;
  }

  function decisionLabel(dec: SuggestionDecision | string): string {
    const map: Record<string, string> = {
      pending: "Chưa xử lý",
      accepted: "Đã chấp nhận",
      edited: "Đã tùy chỉnh",
      ignored: "Đã bỏ qua",
    };
    return map[dec] || dec;
  }

  function severityLabel(sev: SeverityLevel | string): string {
    const map: Record<string, string> = {
      high: "Mức cao",
      medium: "Trung bình",
      low: "Lưu ý nhẹ",
    };
    return map[sev] || sev;
  }

  function statusLabel(status: EvidenceStatus | string): string {
    const map: Record<string, string> = {
      SUPPORTED: "Có bằng chứng",
      CONTRADICTORY: "Mâu thuẫn",
      INSUFFICIENT_EVIDENCE: "Thiếu bằng chứng",
      NEEDS_REVIEW: "Cần rà soát",
    };
    return map[status] || status;
  }

  function checklistLabel(status: ChecklistStatus | string): string {
    const map: Record<string, string> = {
      present: "Đã có trong bài",
      missing_source_has: "Thiếu (nguồn có)",
      missing_source_lacks: "Thiếu (chưa có dữ liệu nguồn)",
      "n/a": "Không áp dụng",
    };
    return map[status] || status;
  }

  function productName(pt: string): string {
    const found = state.productTypes.find((x) => x.product_type === pt);
    return found ? found.display_name : pt;
  }

  // ===================== THEME TOGGLE (Light default) =====================
  function applyTheme(theme: Theme): void {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("aqp_theme", theme);
  }

  function toggleTheme(): void {
    const curr = (document.documentElement.getAttribute("data-theme") || "light") as Theme;
    applyTheme(curr === "light" ? "dark" : "light");
  }

  // ===================== API CLIENT =====================
  async function api(
    path: string,
    options: ApiOptions & { rawResponse: true }
  ): Promise<Response>;
  async function api<T = unknown>(
    path: string,
    options?: ApiOptions & { rawResponse?: false }
  ): Promise<T>;
  async function api<T = unknown>(
    path: string,
    options: ApiOptions = {}
  ): Promise<T | Response> {
    const headers: Record<string, string> = { ...(options.headers || {}) };
    if (state.token) {
      headers["Authorization"] = `Bearer ${state.token}`;
    }
    if (options.json !== undefined) {
      headers["Content-Type"] = "application/json";
    }
    const res = await fetch(path, {
      method: options.method || "GET",
      headers,
      body: options.json !== undefined ? JSON.stringify(options.json) : options.body,
    });
    if (res.status === 401 && !path.startsWith("/api/auth/")) {
      logoutLocal();
      throw new Error("Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.");
    }
    if (!res.ok) {
      let detail = `Lỗi HTTP ${res.status}`;
      try {
        const err = (await res.json()) as { detail?: string };
        detail = err.detail || detail;
      } catch {
        // Ignore JSON parse error on error response
      }
      throw new Error(detail);
    }
    if (options.rawResponse) {
      return res;
    }
    const ct = res.headers.get("content-type") || "";
    if (ct.includes("application/json")) {
      return (await res.json()) as T;
    }
    return res;
  }

  // ===================== ACTIVE REVIEW TIMER =====================
  function getActiveReviewSeconds(): number {
    let totalMs = state.timerAccumulatedMs;
    if (state.timerRunning && state.timerStartedAt !== null) {
      totalMs += Date.now() - state.timerStartedAt;
    }
    return Math.round((totalMs / 1000) * 100) / 100;
  }

  function renderTimer(): void {
    $("timer-text").textContent = formatDuration(getActiveReviewSeconds());
    $("timer-badge").classList.toggle("paused", !state.timerRunning);
  }

  function startReviewTimer(reset = true): void {
    if (reset) {
      state.timerAccumulatedMs = 0;
    }
    state.timerRunning = !document.hidden && document.hasFocus();
    state.timerStartedAt = state.timerRunning ? Date.now() : null;
    $("timer-badge").classList.remove("hidden");
    if (state.timerInterval) clearInterval(state.timerInterval);
    state.timerInterval = setInterval(renderTimer, 500);
    renderTimer();
  }

  function pauseReviewTimer(): void {
    if (state.timerRunning && state.timerStartedAt !== null) {
      state.timerAccumulatedMs += Date.now() - state.timerStartedAt;
      state.timerStartedAt = null;
      state.timerRunning = false;
      renderTimer();
    }
  }

  function resumeReviewTimer(): void {
    if ($("view-workspace").classList.contains("hidden")) return;
    if (!state.currentEvaluation) return;
    if (!state.timerRunning) {
      state.timerRunning = true;
      state.timerStartedAt = Date.now();
      renderTimer();
    }
  }

  function stopReviewTimer(): void {
    pauseReviewTimer();
    if (state.timerInterval) {
      clearInterval(state.timerInterval);
      state.timerInterval = null;
    }
  }

  document.addEventListener("visibilitychange", () => {
    if (document.hidden) pauseReviewTimer();
    else resumeReviewTimer();
  });
  window.addEventListener("blur", pauseReviewTimer);
  window.addEventListener("focus", resumeReviewTimer);

  // ===================== VIEW SWITCHER =====================
  function showView(viewId: ViewId): void {
    const views: ViewId[] = ["view-auth", "view-dashboard", "view-workspace"];
    views.forEach((id) => {
      $(id).classList.toggle("hidden", id !== viewId);
    });
    if (viewId !== "view-workspace") {
      stopReviewTimer();
    }
  }

  function logoutLocal(): void {
    state.token = null;
    state.user = null;
    localStorage.removeItem("aqp_token");
    showView("view-auth");
  }

  // ===================== AUTH LOGIC =====================
  function setAuthMode(mode: AuthMode): void {
    state.authMode = mode;
    $("tab-login").classList.toggle("active", mode === "login");
    $("tab-register").classList.toggle("active", mode === "register");
    $("field-display-name").classList.toggle("hidden", mode === "login");
    $("auth-submit-btn").textContent = mode === "login" ? "Đăng nhập" : "Tạo tài khoản";
    $("auth-error").classList.add("hidden");
  }

  async function handleAuthSubmit(e: SubmitEvent): Promise<void> {
    e.preventDefault();
    $("auth-error").classList.add("hidden");
    const username = $<HTMLInputElement>("auth-username").value.trim();
    const password = $<HTMLInputElement>("auth-password").value;
    const display_name = $<HTMLInputElement>("auth-display-name").value.trim();

    try {
      const endpoint =
        state.authMode === "login" ? "/api/auth/login" : "/api/auth/register";
      const data = await api<AuthResponse>(endpoint, {
        method: "POST",
        json: { username, password, display_name },
      });
      state.token = data.token;
      state.user = {
        user_id: data.user_id,
        username: data.username,
        display_name: data.display_name,
      };
      localStorage.setItem("aqp_token", state.token);
      await loadDashboard();
    } catch (err) {
      $("auth-error").textContent = getErrorMessage(err);
      $("auth-error").classList.remove("hidden");
    }
  }

  // ===================== DASHBOARD =====================
  async function loadDashboard(search = ""): Promise<void> {
    showView("view-dashboard");
    $("dash-user-pill").textContent =
      state.user?.display_name || state.user?.username || "";
    try {
      const q = search ? `?q=${encodeURIComponent(search)}` : "";
      state.articles = await api<ArticleListItem[]>(`/api/articles${q}`);
      renderArticleGrid();
    } catch (err) {
      toast(getErrorMessage(err), true);
    }
  }

  function renderArticleGrid(): void {
    const grid = $("article-grid");
    const empty = $("article-empty");
    grid.innerHTML = "";
    if (!state.articles.length) {
      empty.classList.remove("hidden");
      return;
    }
    empty.classList.add("hidden");

    for (const art of state.articles) {
      const card = document.createElement("div");
      card.className = "article-card";
      card.innerHTML = `
        <div>
          <div class="article-card-top">
            <span class="card-tag">${escHtml(productName(art.product_type))}</span>
            <button class="btn btn-danger-ghost btn-sm btn-del-art" type="button" title="Xóa bài viết">Xóa</button>
          </div>
          <h3>${escHtml(art.title)}</h3>
          <div class="muted small">Phiên bản v${art.current_version} · ${escHtml(sessionStateLabel(art.session_state))}</div>
        </div>
        <div class="article-card-meta">
          <span>${formatDate(art.updated_at)} · ${art.source_count} nguồn</span>
          <span>${art.evaluation_count} lần chấm</span>
        </div>
      `;
      card.addEventListener("click", (ev: MouseEvent) => {
        const target = ev.target as HTMLElement | null;
        if (target?.closest(".btn-del-art")) return;
        void openWorkspace(art.article_id);
      });
      const delBtn = card.querySelector<HTMLButtonElement>(".btn-del-art");
      delBtn?.addEventListener("click", async (ev: MouseEvent) => {
        ev.stopPropagation();
        if (!confirm(`Xóa bài viết "${art.title}"?`)) return;
        try {
          await api(`/api/articles/${art.article_id}`, { method: "DELETE" });
          toast("Đã xóa bài viết.");
          await loadDashboard($<HTMLInputElement>("dashboard-search").value.trim());
        } catch (err) {
          toast(getErrorMessage(err), true);
        }
      });
      grid.appendChild(card);
    }
  }

  // ===================== WORKSPACE =====================
  async function openWorkspace(articleId: string): Promise<void> {
    try {
      const detail = await api<ArticleDetail>(`/api/articles/${articleId}`);
      state.currentArticle = detail;
      const latestVer = detail.versions[detail.versions.length - 1];
      state.workingText = latestVer?.text || "";
      state.currentEvaluation = detail.evaluations.length ? detail.evaluations[0] : null;
      state.selectedClaimId = null;
      state.inspectMode = null;

      if (state.currentEvaluation) {
        const hasTone =
          (state.currentEvaluation.tone_warnings || []).length > 0 ||
          (state.currentEvaluation.technical_notes || []).length > 0;
        const hasComp = (state.currentEvaluation.completeness || []).length > 0;
        state.maxCompletedStep = hasTone ? 3 : hasComp ? 2 : 1;
        state.currentStep = 1;
      } else {
        state.currentStep = 1;
        state.maxCompletedStep = 1;
      }

      showView("view-workspace");
      renderWorkspace();

      if (state.currentEvaluation) {
        setEditorMode("review");
        startReviewTimer(true);
      } else {
        setEditorMode("edit");
        $("timer-badge").classList.add("hidden");
      }
    } catch (err) {
      toast(getErrorMessage(err), true);
    }
  }

  function renderWorkspace(): void {
    const art = state.currentArticle;
    if (!art) return;

    $<HTMLInputElement>("ws-title-input").value = art.title;
    $<HTMLSelectElement>("ws-product-type").value = art.product_type;
    $("ws-version-pill").textContent = `v${art.current_version}`;
    $("ws-session-state").textContent = sessionStateLabel(art.session_state);
    $<HTMLTextAreaElement>("article-textarea").value = state.workingText;

    const hasEval = Boolean(state.currentEvaluation);
    $<HTMLButtonElement>("mode-btn-review").disabled = !hasEval;
    $("ws-export-wrap").classList.toggle("hidden", !hasEval);
    $("btn-save-edit").classList.toggle("hidden", !hasEval);
    $("btn-reevaluate").classList.toggle("hidden", !hasEval);

    renderSources();
    renderUnsavedBanner();
    renderEditMetricsStrip();
    renderRightPanel();
    if (hasEval) {
      renderAnnotatedArticle();
    }
  }

  function renderUnsavedBanner(): void {
    const art = state.currentArticle;
    if (!art || !state.currentEvaluation) {
      $("unsaved-banner").classList.add("hidden");
      return;
    }
    const latestVer = art.versions[art.versions.length - 1];
    const changed = state.workingText.trim() !== (latestVer?.text || "").trim();
    $("unsaved-banner").classList.toggle("hidden", !changed);
  }

  function renderEditMetricsStrip(): void {
    const art = state.currentArticle;
    if (!art) return;
    const latestVer = art.versions[art.versions.length - 1];
    const m = latestVer?.editing_metrics;
    if (!m) {
      $("edit-metrics-strip").innerHTML = "Bản gốc v1 (chưa có dữ liệu hiệu đính).";
      return;
    }
    $("edit-metrics-strip").innerHTML = `
      <strong>Mức độ chỉnh sửa: ${m.edit_ratio}%</strong> ·
      +${m.words_added} thêm / -${m.words_deleted} xóa / ~${m.words_substituted} sửa ·
      Thời gian rà soát: <strong>${m.active_review_seconds}s</strong>
    `;
  }

  function renderSources(): void {
    const art = state.currentArticle;
    if (!art) return;
    const list = $("source-list");
    const empty = $("source-empty");
    const sources = art.sources || [];
    $("source-count-badge").textContent = String(sources.length);
    list.innerHTML = "";

    if (!sources.length) {
      empty.classList.remove("hidden");
      return;
    }
    empty.classList.add("hidden");

    const locked = (art.evaluations || []).length > 0;
    for (const src of sources) {
      const el = document.createElement("div");
      el.className = "source-item";
      el.innerHTML = `
        <div class="source-item-main">
          <div class="source-item-name" title="${escHtml(src.filename)}">${escHtml(src.filename)}</div>
          <div class="source-item-meta">${src.record_count} đoạn dữ liệu</div>
        </div>
        ${locked ? "" : `<button class="btn btn-danger-ghost btn-sm btn-rm-src" type="button">×</button>`}
      `;
      el.querySelector(".source-item-main")?.addEventListener("click", () =>
        openSourcePreview(src)
      );
      const rmBtn = el.querySelector<HTMLButtonElement>(".btn-rm-src");
      if (rmBtn) {
        rmBtn.addEventListener("click", async () => {
          try {
            await api(`/api/articles/${art.article_id}/sources/${src.source_id}`, {
              method: "DELETE",
            });
            toast("Đã xóa nguồn bằng chứng.");
            await refreshCurrentArticle();
          } catch (err) {
            toast(getErrorMessage(err), true);
          }
        });
      }
      list.appendChild(el);
    }
  }

  function openSourcePreview(src: EvidenceSource): void {
    $("preview-source-title").textContent = src.filename;
    const body = $("preview-source-body");
    body.innerHTML = (src.records || [])
      .map(
        (r) => `
        <div class="preview-record-item">
          <div class="small muted"><strong>${escHtml(r.record_id)}</strong></div>
          <div>${escHtml(r.text)}</div>
        </div>
      `
      )
      .join("");
    $("modal-source-preview").classList.remove("hidden");
  }

  // ===================== CENTER PANEL & ANNOTATED ARTICLE =====================
  function setEditorMode(mode: EditorMode): void {
    const isEdit = mode === "edit";
    $("mode-btn-edit").classList.toggle("active", isEdit);
    $("mode-btn-review").classList.toggle("active", !isEdit);
    $("editor-write-pane").classList.toggle("hidden", !isEdit);
    $("editor-review-pane").classList.toggle("hidden", isEdit);
    if (!isEdit && state.currentEvaluation) {
      renderAnnotatedArticle();
    }
  }

  function renderAnnotatedArticle(): void {
    const ev = state.currentEvaluation;
    const container = $("annotated-article");
    if (!ev || ev.run_status !== "completed") {
      container.textContent = state.workingText;
      return;
    }

    const baseText = ev.article_text || "";
    const claims = [...(ev.claims || [])].sort((a, b) => a.span[0] - b.span[0]);

    let html = "";
    let cursor = 0;

    claims.forEach((claim, idx) => {
      const [start, end] = claim.span;
      if (start < cursor || end > baseText.length) return;

      html += escHtml(baseText.slice(cursor, start));
      const claimSlice = baseText.slice(start, end);
      const isSelected = state.selectedClaimId === claim.claim_id;
      const hasSuggestion = Boolean(claim.suggestion);
      const badgeNum = idx + 1;

      html += `
        <span class="claim-span status-${escHtml(claim.evidence_status)} ${isSelected ? "active-claim" : ""}" data-claim-id="${escHtml(claim.claim_id)}">${escHtml(claimSlice)}</span><span class="claim-badge-wrap" tabindex="0">
          <span class="claim-num-badge" title="Luận điểm #${badgeNum}: ${escHtml(statusLabel(claim.evidence_status))}">${badgeNum}</span>
          <span class="claim-hover-menu">
            <button class="hover-menu-btn" type="button" data-action="detail" data-claim-id="${escHtml(claim.claim_id)}">Xem chi tiết</button>
            <button class="hover-menu-btn" type="button" data-action="suggestion" data-claim-id="${escHtml(claim.claim_id)}" ${hasSuggestion ? "" : "disabled"}>Xem gợi ý chỉnh sửa</button>
          </span>
        </span>
      `;
      cursor = end;
    });

    html += escHtml(baseText.slice(cursor));
    container.innerHTML = html;

    container.querySelectorAll<HTMLButtonElement>(".hover-menu-btn").forEach((btn) => {
      btn.addEventListener("click", (e: MouseEvent) => {
        e.stopPropagation();
        const cid = btn.dataset.claimId;
        const action = btn.dataset.action as InspectMode | undefined;
        if (cid && action) {
          inspectClaim(cid, action);
        }
      });
    });

    container.querySelectorAll<HTMLElement>(".claim-span").forEach((spanEl) => {
      spanEl.addEventListener("click", () => {
        const cid = spanEl.dataset.claimId;
        if (cid) {
          inspectClaim(cid, "detail");
        }
      });
    });
  }

  // ===================== RIGHT PANEL RENDERING =====================
  function setRightView(mode: RightViewMode): void {
    $("right-pre-eval").classList.toggle("hidden", mode !== "pre");
    $("right-loading").classList.toggle("hidden", mode !== "loading");
    $("right-results").classList.toggle("hidden", mode !== "results");
  }

  function setStudioTab(tab: StudioTab): void {
    const isOverview = tab === "overview";
    $("studio-tab-overview").classList.toggle("active", isOverview);
    $("studio-tab-inspect").classList.toggle("active", !isOverview);
    $("studio-overview-pane").classList.toggle("hidden", !isOverview);
    $("studio-inspect-pane").classList.toggle("hidden", isOverview);
  }

  function renderRightPanel(): void {
    const ev = state.currentEvaluation;
    if (!ev) {
      setRightView("pre");
      return;
    }
    setRightView("results");

    if (ev.run_status === "EVALUATION_FAILED") {
      $("eval-failed-banner").classList.remove("hidden");
      $("eval-failed-banner").innerHTML = `
        <strong>Không thể hoàn tất đánh giá</strong> cho phiên bản này. Vui lòng thử lại.
      `;
      $("needs-review-banner").classList.add("hidden");
      $("studio-overview-pane").innerHTML = "";
      return;
    }
    $("eval-failed-banner").classList.add("hidden");

    const s = ev.summary;
    if (s && s.needs_review) {
      $("needs-review-banner").classList.remove("hidden");
      $("needs-review-banner").innerHTML = `
        <strong>Cần biên tập viên rà soát trước khi đăng</strong>
        <ul style="margin:6px 0 0;padding-left:18px;">
          ${s.needs_review_reasons.map((r) => `<li>${escHtml(r)}</li>`).join("")}
        </ul>
      `;
    } else {
      $("needs-review-banner").classList.add("hidden");
    }

    renderStepper();
    renderOverviewPane(ev);
    if (state.currentStep === 1 && state.selectedClaimId && state.inspectMode) {
      renderInspectPane(ev);
    }
  }

  function renderStepper(): void {
    document
      .querySelectorAll<HTMLButtonElement>("#step-progress-bar .stepper-item")
      .forEach((btn) => {
        const stepNum = Number(btn.dataset.step);
        btn.disabled = stepNum > state.maxCompletedStep;
        btn.classList.toggle("active", stepNum === state.currentStep);
        btn.classList.toggle(
          "done",
          stepNum < state.currentStep && stepNum <= state.maxCompletedStep
        );
      });
    $("studio-tabs-bar").classList.toggle("hidden", state.currentStep !== 1);
    if (state.currentStep !== 1) {
      setStudioTab("overview");
    }
  }

  function renderOverviewPane(ev: Evaluation): void {
    const s = ev.summary;
    const pane = $("studio-overview-pane");

    const claimsQuickHtml = (ev.claims || [])
      .map(
        (c, i) => `
        <div class="checklist-row" style="cursor:pointer;" data-jump-claim="${escHtml(c.claim_id)}">
          <div style="display:flex;justify-content:space-between;gap:6px;align-items:center;">
            <strong>Luận điểm #${i + 1}</strong>
            <span class="pill pill-${escHtml(c.evidence_status)}">${escHtml(statusLabel(c.evidence_status))}</span>
          </div>
          <div class="small muted" style="margin-top:3px;">${escHtml(c.text)}</div>
        </div>
      `
      )
      .join("");

    const checklistHtml = (ev.completeness || [])
      .map((item) => {
        const sugg = item.suggestion;
        const canAccept =
          item.status === "missing_source_has" &&
          Boolean(sugg?.text) &&
          Boolean(item.evidence_anchor);
        return `
          <div class="checklist-row">
            <div style="display:flex;justify-content:space-between;gap:8px;align-items:center;">
              <strong>${escHtml(item.label)}</strong>
              <span class="pill ${item.status === "present" ? "pill-SUPPORTED" : item.status === "missing_source_has" ? "pill-INSUFFICIENT_EVIDENCE" : "pill-info"}">${escHtml(checklistLabel(item.status))}</span>
            </div>
            ${item.note ? `<div class="small muted" style="margin-top:3px;">${escHtml(item.note)}</div>` : ""}
            ${
              canAccept && sugg && item.evidence_anchor
                ? `<div class="anchor-box">
                    <div><strong>Gợi ý bổ sung từ nguồn:</strong> ${escHtml(sugg.text)}</div>
                    <div class="small muted" style="margin-top:4px;">Nguồn: [${escHtml(item.evidence_anchor.source_id)} | ${escHtml(item.evidence_anchor.record_id)}]</div>
                    <div class="decision-row">
                      <button class="btn btn-primary btn-sm btn-accept-checklist" data-field-id="${escHtml(item.field_id)}" type="button" ${sugg.user_decision === "accepted" ? "disabled" : ""}>
                        ${sugg.user_decision === "accepted" ? "Đã chấp nhận" : "Chấp nhận bổ sung"}
                      </button>
                    </div>
                  </div>`
                : ""
            }
          </div>
        `;
      })
      .join("");

    const mediaHtml =
      ev.media_reminder && ev.media_reminder.needed
        ? `<div class="alert-banner" style="margin-top:8px;">
            <strong>Gợi ý đính kèm hình ảnh/video thực tế:</strong> ${escHtml(ev.media_reminder.reason)}
            ${ev.media_reminder.detected_specs.length ? `<div class="small" style="margin-top:4px;">Thông số phát hiện: ${escHtml(ev.media_reminder.detected_specs.join(", "))}</div>` : ""}
          </div>`
        : "";

    const toneHtml = (ev.tone_warnings || []).length
      ? ev.tone_warnings
          .map(
            (w) => `
          <div class="tone-row">
            <div style="display:flex;justify-content:space-between;gap:6px;">
              <strong>"${escHtml(w.excerpt)}"</strong>
              <span class="pill pill-CONTRADICTORY">${escHtml(severityLabel(w.severity))}</span>
            </div>
            <div class="small muted" style="margin-top:3px;">${escHtml(w.reason)}</div>
            <div class="small muted"><em>Cần biên tập viên rà soát — không phải kết luận pháp lý.</em></div>
            ${
              w.suggestion
                ? w.suggestion.text
                  ? `<div class="anchor-box">
                      <div><strong>Gợi ý trung tính:</strong> ${escHtml(w.suggestion.text)}</div>
                      <div class="decision-row">
                        <button class="btn btn-primary btn-sm btn-accept-tone" data-warning-id="${escHtml(w.warning_id)}" type="button" ${w.suggestion.user_decision === "accepted" ? "disabled" : ""}>
                          ${w.suggestion.user_decision === "accepted" ? "Đã chấp nhận" : "Chấp nhận chỉnh sửa"}
                        </button>
                      </div>
                    </div>`
                  : `<div class="anchor-box">
                      <div><strong>${escHtml(w.suggestion.title)}</strong></div>
                      <div class="small muted" style="margin-top:4px;">${escHtml(w.suggestion.limit_note)}</div>
                      <div class="decision-row">
                        <button class="btn btn-primary btn-sm btn-remove-tone" data-warning-id="${escHtml(w.warning_id)}" type="button" ${w.suggestion.user_decision === "accepted" ? "disabled" : ""}>
                          ${w.suggestion.user_decision === "accepted" ? "Đã xóa khỏi bài" : "Xóa câu này khỏi bài"}
                        </button>
                        <button class="btn btn-ghost btn-sm btn-ignore-tone" data-warning-id="${escHtml(w.warning_id)}" type="button" ${w.suggestion.user_decision !== "pending" ? "disabled" : ""}>
                          Bỏ qua
                        </button>
                      </div>
                    </div>`
                : ""
            }
          </div>
        `
          )
          .join("")
      : `<div class="small muted">Không phát hiện cụm từ phóng đại cần cảnh báo.</div>`;

    const techHtml = (ev.technical_notes || []).length
      ? ev.technical_notes
          .map((t, idx) => {
            const nid = t.note_id || `TECH-${String(idx + 1).padStart(3, "0")}`;
            const accepted = t.user_decision === "accepted";
            return `
          <div class="tone-row">
            <strong>${escHtml(t.term)}</strong>
            <div class="small" style="margin-top:3px;">${escHtml(t.plain_explanation)}</div>
            <div class="small muted" style="margin-top:2px;">${escHtml(t.limit_note)}</div>
            <div class="decision-row">
              <button class="btn btn-primary btn-sm btn-accept-tech" data-note-id="${escHtml(nid)}" type="button" ${accepted ? "disabled" : ""}>
                ${accepted ? "Đã chấp nhận" : "Chấp nhận chỉnh sửa"}
              </button>
            </div>
          </div>
        `;
          })
          .join("")
      : `<div class="small muted">Không phát hiện thông số kỹ thuật khó hiểu cần giải thích thêm.</div>`;

    if (state.currentStep === 1) {
      pane.innerHTML = `
        <div class="metric-grid">
          <div class="metric-card">
            <div class="metric-label">Độ khớp tài liệu nguồn</div>
            <div class="metric-val">${Math.round((s?.d1_supported_rate || 0) * 100)}%</div>
            <div class="small muted">${s?.d1_supported_count || 0} khớp · ${s?.d1_contradictory_count || 0} mâu thuẫn · ${s?.d1_insufficient_count || 0} thiếu</div>
          </div>
          <div class="metric-card">
            <div class="metric-label">Độ chính xác dẫn chứng</div>
            <div class="metric-val">${Math.round((s?.d4_valid_anchor_rate || 0) * 100)}%</div>
            <div class="small muted">Xử lý trong ${ev.latency_s}s</div>
          </div>
        </div>

        <div class="section-card">
          <h4>Bước 1/3 — Đối chiếu luận điểm <span>${(ev.claims || []).length}</span></h4>
          ${claimsQuickHtml || `<div class="small muted">Không tìm thấy luận điểm cần kiểm chứng.</div>`}
        </div>

        <div class="step-next-box">
          <p class="small muted" style="margin:0;">Hoàn tất sửa các dữ kiện sai hoặc thiếu ở Bước 1, sau đó chuyển sang kiểm tra thông tin cốt lõi trên văn bản mới.</p>
          <button id="btn-next-step2" class="btn btn-primary btn-full" type="button">Tiếp theo: Kiểm tra thông tin cốt lõi →</button>
        </div>
      `;
      pane.querySelectorAll<HTMLElement>("[data-jump-claim]").forEach((el) => {
        el.addEventListener("click", () => {
          const cid = el.dataset.jumpClaim;
          if (cid) inspectClaim(cid, "detail");
        });
      });
      $("btn-next-step2").addEventListener("click", () => void runStep2());
      return;
    }

    if (state.currentStep === 2) {
      pane.innerHTML = `
        <div class="metric-grid">
          <div class="metric-card">
            <div class="metric-label">Tính đầy đủ thông tin</div>
            <div class="metric-val">${Math.round((s?.d2_present_rate || 0) * 100)}%</div>
            <div class="small muted">${s?.d2_missing_source_has_count || 0} có trong nguồn · ${s?.d2_missing_source_lacks_count || 0} nguồn chưa có</div>
          </div>
          <div class="metric-card">
            <div class="metric-label">Tổng thời gian xử lý</div>
            <div class="metric-val">${ev.latency_s}s</div>
            <div class="small muted">Cộng dồn từ Bước 1</div>
          </div>
        </div>

        <div class="section-card">
          <h4>Bước 2/3 — Kiểm tra thông tin cốt lõi</h4>
          ${checklistHtml}
          ${mediaHtml}
        </div>

        <div class="step-next-box">
          <p class="small muted" style="margin:0;">Bổ sung xong các thông tin còn thiếu từ nguồn, sau đó chuyển sang rà soát văn phong và giải thích thông số.</p>
          <button id="btn-next-step3" class="btn btn-primary btn-full" type="button">Tiếp theo: Rà soát văn phong & thông số →</button>
        </div>
      `;
      pane.querySelectorAll<HTMLButtonElement>(".btn-accept-checklist").forEach((btn) => {
        btn.addEventListener("click", () => {
          const fieldId = btn.dataset.fieldId;
          if (fieldId) void acceptChecklistSuggestion(fieldId);
        });
      });
      $("btn-next-step3").addEventListener("click", () => void runStep3());
      return;
    }

    pane.innerHTML = `
      <div class="metric-grid">
        <div class="metric-card">
          <div class="metric-label">Cảnh báo văn phong</div>
          <div class="metric-val">${s?.d3_warning_count || 0}</div>
          <div class="small muted">${s?.d3_high_severity_count || 0} mức độ cao</div>
        </div>
        <div class="metric-card">
          <div class="metric-label">Thông số cần giải thích</div>
          <div class="metric-val">${(ev.technical_notes || []).length}</div>
          <div class="small muted">Tổng xử lý ${ev.latency_s}s</div>
        </div>
      </div>

      <div class="section-card">
        <h4>Bước 3/3 — Rà soát văn phong & quảng cáo</h4>
        ${toneHtml}
      </div>

      <div class="section-card">
        <h4>Giải thích thông số kỹ thuật</h4>
        ${techHtml}
      </div>

      <div class="step-next-box">
        <p class="small muted" style="margin:0;">Đã hoàn tất 3 bước kiểm định tuần tự. Bấm <strong>Lưu bản hiệu đính</strong> ở thanh dưới để chốt phiên bản mới và ghi nhận chỉ số chỉnh sửa.</p>
      </div>
    `;
    pane.querySelectorAll<HTMLButtonElement>(".btn-accept-tone").forEach((btn) => {
      btn.addEventListener("click", () => {
        const wid = btn.dataset.warningId;
        if (wid) void acceptToneSuggestion(wid);
      });
    });
    pane.querySelectorAll<HTMLButtonElement>(".btn-remove-tone").forEach((btn) => {
      btn.addEventListener("click", () => {
        const wid = btn.dataset.warningId;
        if (wid) void removeToneSentence(wid);
      });
    });
    pane.querySelectorAll<HTMLButtonElement>(".btn-ignore-tone").forEach((btn) => {
      btn.addEventListener("click", () => {
        const wid = btn.dataset.warningId;
        if (wid) void recordDecision("tone", wid, "ignored", null);
      });
    });
    pane.querySelectorAll<HTMLButtonElement>(".btn-accept-tech").forEach((btn) => {
      btn.addEventListener("click", () => {
        const nid = btn.dataset.noteId;
        if (nid) void acceptTechnicalNote(nid);
      });
    });
  }

  function inspectClaim(claimId: string, mode: InspectMode): void {
    state.selectedClaimId = claimId;
    state.inspectMode = mode;
    setStudioTab("inspect");
    renderAnnotatedArticle();
    if (state.currentEvaluation) {
      renderInspectPane(state.currentEvaluation);
    }
  }

  function renderInspectPane(ev: Evaluation): void {
    const pane = $("studio-inspect-pane");
    const claim = (ev.claims || []).find((c) => c.claim_id === state.selectedClaimId);
    if (!claim) return;

    const claimIndex = ev.claims.findIndex((c) => c.claim_id === claim.claim_id) + 1;
    const codesHtml = claim.failure_codes.length
      ? claim.failure_codes
          .map((fc) => `<span class="pill pill-err">${escHtml(failureCodeLabel(fc))}</span>`)
          .join("")
      : `<span class="pill pill-SUPPORTED">Không phát hiện mã lỗi</span>`;

    const anchorsHtml = claim.evidence_anchors.length
      ? claim.evidence_anchors
          .map(
            (a) => `
          <div class="anchor-box ${a.valid ? "" : "invalid"}">
            <div style="display:flex;justify-content:space-between;gap:6px;">
              <strong>[${escHtml(a.source_id)} | ${escHtml(a.record_id)}]</strong>
              <span class="pill ${a.valid ? "pill-SUPPORTED" : "pill-CONTRADICTORY"}">
                ${a.valid ? "Khớp tài liệu gốc" : "Không khớp tài liệu gốc"}
              </span>
            </div>
            <div style="margin-top:4px;">"${escHtml(a.excerpt)}"</div>
          </div>
        `
          )
          .join("")
      : `<div class="small muted" style="margin-top:6px;">Không có đoạn trích bằng chứng phù hợp trong tập nguồn hiện tại.</div>`;

    if (state.inspectMode === "detail") {
      pane.innerHTML = `
        <div class="section-card">
          <h4>
            <span>Chi tiết luận điểm #${claimIndex}</span>
            <span class="pill pill-${escHtml(claim.evidence_status)}">${escHtml(statusLabel(claim.evidence_status))}</span>
          </h4>
          <p style="margin:0 0 10px;font-weight:500;">"${escHtml(claim.text)}"</p>
          <div style="margin-bottom:10px;">${codesHtml}</div>
          <div class="small"><strong>Lập luận chẩn đoán:</strong> ${escHtml(claim.reason)}</div>
        </div>

        <div class="section-card">
          <h4>Dẫn chứng đối chiếu</h4>
          ${anchorsHtml}
        </div>

        ${
          claim.suggestion
            ? `<button id="btn-switch-to-sugg" class="btn btn-secondary btn-full" type="button">Xem gợi ý chỉnh sửa cho luận điểm này →</button>`
            : ""
        }
      `;
      const swBtn = $opt<HTMLButtonElement>("btn-switch-to-sugg");
      if (swBtn) {
        swBtn.addEventListener("click", () => inspectClaim(claim.claim_id, "suggestion"));
      }
      return;
    }

    const sugg = claim.suggestion;
    if (!sugg) {
      pane.innerHTML = `<div class="panel-empty"><p class="muted">Luận điểm này không có gợi ý chỉnh sửa.</p></div>`;
      return;
    }

    const isDecided = sugg.user_decision !== "pending";
    const disabledAttr = isDecided ? "disabled" : "";

    const decisionBadge = isDecided
      ? `<span class="pill pill-info">${escHtml(decisionLabel(sugg.user_decision))}</span>`
      : "";

    const rewriteSection = sugg.text
      ? `
        <label class="small muted" for="sugg-textarea" style="display:block;margin-top:10px;">
          Nội dung gợi ý (bạn có thể chỉnh sửa trước khi áp dụng):
        </label>
        <textarea id="sugg-textarea" class="suggestion-edit-area" ${disabledAttr}>${escHtml(sugg.applied_text || sugg.text)}</textarea>
        <div class="decision-row">
          <button id="btn-accept-sugg" class="btn btn-primary btn-sm" type="button" ${disabledAttr}>Chấp nhận chỉnh sửa</button>
          <button id="btn-edit-sugg" class="btn btn-secondary btn-sm" type="button" ${disabledAttr}>Sửa & Áp dụng</button>
          <button id="btn-ignore-sugg" class="btn btn-ghost btn-sm" type="button" ${disabledAttr}>Bỏ qua</button>
        </div>
      `
      : sugg.action_type === "remove_claim"
      ? `
        <div class="alert-banner" style="margin-top:10px;">
          <strong>${escHtml(sugg.title)}</strong><br/>
          <span class="small">${escHtml(sugg.limit_note)}</span>
        </div>
        <div class="decision-row">
          <button id="btn-remove-claim-sugg" class="btn btn-primary btn-sm" type="button" ${disabledAttr}>Xóa đoạn này khỏi bài</button>
          <button id="btn-ignore-sugg" class="btn btn-ghost btn-sm" type="button" ${disabledAttr}>Bỏ qua</button>
        </div>
      `
      : sugg.action_type === "verify_source"
      ? `
        <div class="anchor-box" style="margin-top:10px;">
          <strong>${escHtml(sugg.title)}</strong><br/>
          <span class="small muted">Nội dung này đã khớp với tài liệu nguồn. Bạn không cần chỉnh sửa thêm trừ khi muốn thay đổi cách diễn đạt.</span>
        </div>
      `
      : `
        <div class="alert-banner" style="margin-top:10px;">
          <strong>Đề xuất xử lý:</strong> ${escHtml(sugg.title)}<br/>
          <span class="small">Tài liệu nguồn hiện chưa có dữ kiện cho phần này nên hệ thống không tự viết thêm thông tin mới.</span>
        </div>
        <div class="decision-row">
          <button id="btn-remove-claim-sugg" class="btn btn-primary btn-sm" type="button" ${disabledAttr}>Xóa câu này khỏi bài</button>
          <button id="btn-manual-edit-jump" class="btn btn-secondary btn-sm" type="button">Mở trình soạn thảo để tự sửa</button>
          <button id="btn-ignore-sugg" class="btn btn-ghost btn-sm" type="button" ${disabledAttr}>Bỏ qua</button>
        </div>
      `;

    pane.innerHTML = `
      <div class="section-card">
        <h4>
          <span>Gợi ý chỉnh sửa #${claimIndex}</span>
          ${decisionBadge}
        </h4>
        <div style="margin-bottom:8px;">${codesHtml}</div>
        <div class="small"><strong>Đoạn gốc:</strong> "${escHtml(claim.text)}"</div>
        <div class="small muted" style="margin-top:6px;"><strong>Lưu ý giới hạn:</strong> ${escHtml(sugg.limit_note)}</div>
        ${rewriteSection}
      </div>

      <div class="section-card">
        <h4>Căn cứ bằng chứng của gợi ý</h4>
        ${anchorsHtml}
      </div>

      <button id="btn-switch-to-detail" class="btn btn-ghost btn-full btn-sm" type="button">← Quay lại xem chi tiết lỗi & dẫn chứng</button>
    `;

    $("btn-switch-to-detail").addEventListener("click", () =>
      inspectClaim(claim.claim_id, "detail")
    );

    const acceptBtn = $opt<HTMLButtonElement>("btn-accept-sugg");
    if (acceptBtn && sugg.text) {
      const suggestionText = sugg.text;
      acceptBtn.addEventListener("click", () =>
        void applyClaimSuggestion(claim, suggestionText, "accepted")
      );
    }
    const editBtn = $opt<HTMLButtonElement>("btn-edit-sugg");
    if (editBtn) {
      editBtn.addEventListener("click", () => {
        const customText = $<HTMLTextAreaElement>("sugg-textarea").value.trim();
        if (!customText) {
          toast("Nội dung sửa không được để trống.", true);
          return;
        }
        void applyClaimSuggestion(claim, customText, "edited");
      });
    }
    const manualBtn = $opt<HTMLButtonElement>("btn-manual-edit-jump");
    if (manualBtn) {
      manualBtn.addEventListener("click", () => setEditorMode("edit"));
    }
    const removeClaimBtn = $opt<HTMLButtonElement>("btn-remove-claim-sugg");
    if (removeClaimBtn) {
      removeClaimBtn.addEventListener("click", () => void removeClaimFromText(claim));
    }
    const ignoreBtn = $opt<HTMLButtonElement>("btn-ignore-sugg");
    if (ignoreBtn) {
      ignoreBtn.addEventListener("click", () =>
        void recordDecision("claim", claim.claim_id, "ignored", null)
      );
    }
  }

  async function recordDecision(
    targetType: TargetType,
    targetId: string,
    decision: SuggestionDecision,
    appliedText: string | null
  ): Promise<void> {
    const art = state.currentArticle;
    const ev = state.currentEvaluation;
    if (!art || !ev) return;

    try {
      const updatedEval = await api<Evaluation>(
        `/api/articles/${art.article_id}/evaluations/${ev.evaluation_id}/decisions`,
        {
          method: "POST",
          json: {
            target_type: targetType,
            target_id: targetId,
            decision,
            applied_text: appliedText,
          },
        }
      );
      state.currentEvaluation = updatedEval;
      renderRightPanel();
      toast(`Đã cập nhật: ${decisionLabel(decision)}.`);
    } catch (err) {
      toast(getErrorMessage(err), true);
    }
  }

  async function applyClaimSuggestion(
    claim: Claim,
    replacementText: string,
    decision: SuggestionDecision
  ): Promise<void> {
    if (claim.suggestion && claim.suggestion.user_decision !== "pending") return;
    if (state.workingText.includes(claim.text)) {
      state.workingText = state.workingText.replace(claim.text, replacementText);
      $<HTMLTextAreaElement>("article-textarea").value = state.workingText;
      renderUnsavedBanner();
    } else {
      toast("Đoạn gốc đã được thay đổi trước đó; mở tab Soạn thảo để kiểm tra.", true);
    }
    await recordDecision("claim", claim.claim_id, decision, replacementText);
    setEditorMode("edit");
  }

  function splitSentencesSafe(text: string): string[] {
    const sentences: string[] = [];
    let current = "";
    for (let i = 0; i < text.length; i++) {
      const ch = text[i];
      current += ch;
      if (ch === "\n") {
        const s = current.trim();
        if (s) sentences.push(s);
        current = "";
        continue;
      }
      if (ch === "." || ch === "!" || ch === "?") {
        const prev = i > 0 ? text[i - 1] : "";
        const next = i + 1 < text.length ? text[i + 1] : "";
        const isDecimalDot = ch === "." && /\d/.test(prev) && /\d/.test(next);
        if (!isDecimalDot) {
          while (
            i + 1 < text.length &&
            (text[i + 1] === "." || text[i + 1] === "!" || text[i + 1] === "?")
          ) {
            i++;
            current += text[i];
          }
          const s = current.trim();
          if (s) sentences.push(s);
          current = "";
        }
      }
    }
    const tail = current.trim();
    if (tail) sentences.push(tail);
    return sentences;
  }

  function removeSnippetCleanly(sourceText: string, snippet: string): string | null {
    const replaced = replaceSnippetInText(sourceText, snippet, "");
    if (replaced === null) return null;

    let out = replaced
      .replace(/[ \t]{2,}/g, " ")
      .replace(/\n[ \t]+/g, "\n")
      .replace(/\s+([,.;:!?])/g, "$1")
      .replace(/(?:,\s*){2,}/g, ", ")
      .replace(/,\s*([.!?])/g, "$1")
      .replace(
        /(^|[.!?]\s+|\n)(?:Nhờ|Với|Do|Bởi|Theo|Ngoài ra|Bên cạnh đó|Đồng thời|Đặc biệt|Hơn nữa)\s*[,;:]?\s*[.!?]+/gi,
        "$1"
      )
      .replace(/(^|[.!?]\s+|\n)[,;:]+\s*/g, "$1")
      .replace(/(?<!\d)([.!?])(?=[^\s\d.!?"'”’)\]])/g, "$1 ")
      .replace(/[ \t]{2,}/g, " ");

    return out.trim();
  }

  async function removeClaimFromText(claim: Claim): Promise<void> {
    if (claim.suggestion && claim.suggestion.user_decision !== "pending") return;
    const ta = $<HTMLTextAreaElement>("article-textarea");
    const updated = removeSnippetCleanly(ta.value, claim.text);
    if (updated === null) {
      toast("Đoạn gốc đã được thay đổi trước đó; mở tab Soạn thảo để kiểm tra.", true);
      return;
    }
    state.workingText = updated;
    ta.value = updated;
    renderUnsavedBanner();
    await recordDecision("claim", claim.claim_id, "accepted", "");
    setEditorMode("edit");
  }

  async function removeToneSentence(warningId: string): Promise<void> {
    const ev = state.currentEvaluation;
    if (!ev) return;
    const tw = (ev.tone_warnings || []).find((x) => x.warning_id === warningId);
    if (!tw || !tw.suggestion || tw.suggestion.user_decision === "accepted") return;

    const ta = $<HTMLTextAreaElement>("article-textarea");
    const updated = removeSnippetCleanly(ta.value, tw.excerpt);
    if (updated === null) {
      toast(
        "Không tìm thấy câu gốc tương ứng trong bài; hãy chỉnh trực tiếp trong khung soạn thảo.",
        true
      );
      return;
    }
    state.workingText = updated;
    ta.value = updated;
    renderUnsavedBanner();
    await recordDecision("tone", warningId, "accepted", "");
    setEditorMode("edit");
  }

  function insertByFieldPosition(
    text: string,
    fieldId: string,
    sentence: string
  ): string {
    const trimmed = text.trim();
    if (!trimmed) return sentence;

    // Nhóm thông tin bảo quản, hạn dùng, giá bán -> đặt cuối bài là hợp lý nhất
    const endFields = new Set(["storage_guide", "expiry_storage", "price_or_pack"]);
    if (endFields.has(fieldId)) {
      return `${trimmed} ${sentence}`;
    }

    // Tách theo ranh giới câu (bảo toàn dấu chấm trong số thập phân như 6.2 hay 15.5)
    const sentences = splitSentencesSafe(trimmed);
    if (sentences.length <= 1) {
      return `${trimmed} ${sentence}`;
    }

    // Nhóm giống / nguồn gốc / thành phần -> chèn sau câu mở đầu
    const earlyFields = new Set([
      "variety",
      "origin_farm",
      "origin_facility",
      "ingredients",
    ]);
    const insertIdx = earlyFields.has(fieldId) ? 1 : Math.max(1, sentences.length - 1);
    sentences.splice(insertIdx, 0, sentence);
    return sentences.join(" ");
  }

  async function acceptChecklistSuggestion(fieldId: string): Promise<void> {
    const ev = state.currentEvaluation;
    if (!ev) return;
    const item = (ev.completeness || []).find((x) => x.field_id === fieldId);
    if (!item || !item.suggestion || !item.suggestion.text) return;
    if (item.suggestion.user_decision === "accepted") return;

    const appendSentence = item.suggestion.text.trim();
    const ta = $<HTMLTextAreaElement>("article-textarea");
    const currentText = ta.value;

    if (!currentText.includes(appendSentence)) {
      const updated = insertByFieldPosition(currentText, fieldId, appendSentence);
      state.workingText = updated;
      ta.value = updated;
      renderUnsavedBanner();
    }
    await recordDecision("checklist", fieldId, "accepted", appendSentence);
    setEditorMode("edit");
    const pos = ta.value.indexOf(appendSentence);
    if (pos !== -1) {
      ta.focus();
      ta.setSelectionRange(pos, pos + appendSentence.length);
    }
  }

  function replaceSnippetInText(
    sourceText: string,
    snippet: string,
    replacement: string
  ): string | null {
    if (!snippet) return null;
    if (sourceText.includes(snippet)) {
      return sourceText.replace(snippet, replacement);
    }
    const escaped = snippet.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const regex = new RegExp(escaped, "i");
    if (regex.test(sourceText)) {
      return sourceText.replace(regex, replacement);
    }
    return null;
  }

  async function acceptToneSuggestion(warningId: string): Promise<void> {
    const ev = state.currentEvaluation;
    if (!ev) return;
    const tw = (ev.tone_warnings || []).find((x) => x.warning_id === warningId);
    if (!tw || !tw.suggestion || !tw.suggestion.text) return;
    if (tw.suggestion.user_decision === "accepted") return;

    const ta = $<HTMLTextAreaElement>("article-textarea");
    const currentText = ta.value;
    const replacement = tw.suggestion.text.trim();
    const updatedText = replaceSnippetInText(currentText, tw.excerpt, replacement);
    if (updatedText === null) {
      toast(
        "Không tìm thấy đoạn văn gốc tương ứng (có thể bạn đã sửa đoạn này). Hãy chỉnh trực tiếp trong khung soạn thảo.",
        true
      );
      return;
    }

    state.workingText = updatedText;
    ta.value = updatedText;
    renderUnsavedBanner();
    await recordDecision("tone", warningId, "accepted", replacement);
    setEditorMode("edit");
  }

  async function acceptTechnicalNote(noteId: string): Promise<void> {
    const ev = state.currentEvaluation;
    if (!ev) return;
    const notes = ev.technical_notes || [];
    const idx = notes.findIndex(
      (x, i) => (x.note_id || `TECH-${String(i + 1).padStart(3, "0")}`) === noteId
    );
    if (idx === -1) return;
    const tn = notes[idx];
    if (tn.user_decision === "accepted") return;

    const ta = $<HTMLTextAreaElement>("article-textarea");
    const currentText = ta.value;
    const replacement = tn.plain_explanation.trim();
    const updatedText =
      replaceSnippetInText(currentText, tn.excerpt, replacement) ??
      replaceSnippetInText(currentText, tn.term, replacement);

    if (updatedText === null) {
      toast(
        "Không tìm thấy cụm thông số tương ứng trong bài (có thể đoạn này đã được sửa trước đó).",
        true
      );
      return;
    }

    state.workingText = updatedText;
    ta.value = updatedText;
    renderUnsavedBanner();
    await recordDecision("technical_term", noteId, "accepted", replacement);
    setEditorMode("edit");
  }

  // ===================== EVALUATE, SAVE EDIT, RE-EVALUATE, EXPORT =====================
  async function refreshCurrentArticle(): Promise<void> {
    const ta = $opt<HTMLTextAreaElement>("article-textarea");
    const currentInputText = ta ? ta.value : state.workingText;
    const prevArt = state.currentArticle;
    if (!prevArt) return;

    const prevLatestText =
      prevArt.versions[prevArt.versions.length - 1]?.text || "";
    const hasUnsavedTyping = currentInputText !== prevLatestText;

    if (!prevArt.evaluations.length && hasUnsavedTyping) {
      await persistInitialDraftIfNeeded();
    }

    const detail = await api<ArticleDetail>(`/api/articles/${prevArt.article_id}`);
    state.currentArticle = detail;
    const latestVer = detail.versions[detail.versions.length - 1];
    state.workingText = hasUnsavedTyping ? currentInputText : latestVer?.text || "";
    state.currentEvaluation = detail.evaluations.length ? detail.evaluations[0] : null;
    renderWorkspace();
  }

  async function persistInitialDraftIfNeeded(): Promise<void> {
    const art = state.currentArticle;
    if (!art) return;
    if (!art.evaluations.length) {
      await api(`/api/articles/${art.article_id}`, {
        method: "PATCH",
        json: {
          title: $<HTMLInputElement>("ws-title-input").value.trim() || art.title,
          product_type: $<HTMLSelectElement>("ws-product-type").value,
          draft_text: $<HTMLTextAreaElement>("article-textarea").value,
        },
      });
    }
  }

  async function triggerEvaluate(allowEmptyEvidence = false): Promise<void> {
    const art = state.currentArticle;
    if (!art) return;
    const text = $<HTMLTextAreaElement>("article-textarea").value.trim();
    if (!text) {
      toast("Vui lòng nhập nội dung bài viết trước khi đánh giá.", true);
      return;
    }

    if (!art.sources.length && !allowEmptyEvidence) {
      $("modal-empty-evidence").classList.remove("hidden");
      return;
    }

    try {
      if (!art.evaluations.length) {
        await persistInitialDraftIfNeeded();
      } else {
        const latestVer = art.versions[art.versions.length - 1];
        if (state.workingText.trim() !== (latestVer?.text || "").trim()) {
          await saveEditedVersion(true);
        }
      }

      stopReviewTimer();
      $("loading-title").textContent = "Bước 1/3 — Đang đối chiếu bằng chứng...";
      $("loading-desc").textContent =
        "Đang tách luận điểm, kiểm chứng với tài liệu nguồn và tạo gợi ý sửa dữ kiện.";
      setRightView("loading");

      const evalResult = await api<Evaluation>(
        `/api/articles/${art.article_id}/evaluate/step1`,
        {
          method: "POST",
          json: { allow_empty_evidence: allowEmptyEvidence },
        }
      );

      await refreshCurrentArticle();
      state.currentEvaluation = evalResult;
      state.currentStep = 1;
      state.maxCompletedStep = 1;
      state.selectedClaimId = null;
      state.inspectMode = null;

      renderWorkspace();
      setEditorMode("review");
      setStudioTab("overview");
      startReviewTimer(true);
      toast(`Hoàn tất Bước 1/3 trong ${evalResult.latency_s}s.`);
    } catch (err) {
      setRightView(state.currentEvaluation ? "results" : "pre");
      toast(getErrorMessage(err), true);
    }
  }

  async function runStep2(): Promise<void> {
    const art = state.currentArticle;
    const ev = state.currentEvaluation;
    if (!art || !ev) return;

    pauseReviewTimer();
    $("loading-title").textContent = "Bước 2/3 — Đang kiểm tra thông tin cốt lõi...";
    $("loading-desc").textContent =
      "Đang rà soát các thuộc tính sản phẩm trên văn bản bạn vừa hiệu đính.";
    setRightView("loading");

    try {
      const updated = await api<Evaluation>(
        `/api/articles/${art.article_id}/evaluations/${ev.evaluation_id}/step2`,
        {
          method: "POST",
          json: { article_text: $<HTMLTextAreaElement>("article-textarea").value },
        }
      );
      state.currentEvaluation = updated;
      state.currentStep = 2;
      state.maxCompletedStep = Math.max(state.maxCompletedStep, 2);
      setEditorMode("edit");
      renderRightPanel();
      resumeReviewTimer();
      toast("Hoàn tất Bước 2/3 — Kiểm tra thông tin cốt lõi.");
    } catch (err) {
      setRightView("results");
      resumeReviewTimer();
      toast(getErrorMessage(err), true);
    }
  }

  async function runStep3(): Promise<void> {
    const art = state.currentArticle;
    const ev = state.currentEvaluation;
    if (!art || !ev) return;

    pauseReviewTimer();
    $("loading-title").textContent = "Bước 3/3 — Đang rà soát văn phong & thông số...";
    $("loading-desc").textContent =
      "Đang kiểm tra giọng văn truyền thông và bình dân hóa thông số kỹ thuật.";
    setRightView("loading");

    try {
      const updated = await api<Evaluation>(
        `/api/articles/${art.article_id}/evaluations/${ev.evaluation_id}/step3`,
        {
          method: "POST",
          json: { article_text: $<HTMLTextAreaElement>("article-textarea").value },
        }
      );
      state.currentEvaluation = updated;
      state.currentStep = 3;
      state.maxCompletedStep = 3;
      setEditorMode("edit");
      renderRightPanel();
      resumeReviewTimer();
      toast("Hoàn tất Bước 3/3 — Rà soát văn phong & thông số.");
    } catch (err) {
      setRightView("results");
      resumeReviewTimer();
      toast(getErrorMessage(err), true);
    }
  }

  async function saveEditedVersion(silent = false): Promise<void> {
    const art = state.currentArticle;
    if (!art) return;
    const editedText = $<HTMLTextAreaElement>("article-textarea").value;
    const activeSec = getActiveReviewSeconds();

    try {
      const res = await api<EditSaveResponse>(`/api/articles/${art.article_id}/edit`, {
        method: "POST",
        json: { edited_text: editedText, active_review_seconds: activeSec },
      });
      if (!res.created_new_version) {
        if (!silent) toast(res.message);
        return;
      }
      stopReviewTimer();
      await refreshCurrentArticle();
      if (!silent) {
        toast(
          `${res.message} Mức độ chỉnh sửa: ${res.editing_metrics.edit_ratio}% (${res.editing_metrics.active_review_seconds}s).`
        );
      }
    } catch (err) {
      toast(getErrorMessage(err), true);
    }
  }

  async function exportCurrentEvaluation(fmt: ExportFormat): Promise<void> {
    const art = state.currentArticle;
    const ev = state.currentEvaluation;
    if (!art || !ev) return;

    try {
      const reviewSec = getActiveReviewSeconds();
      const res = await api(
        `/api/articles/${art.article_id}/evaluations/${ev.evaluation_id}/export?format=${fmt}&active_review_seconds=${encodeURIComponent(reviewSec)}`,
        { rawResponse: true }
      );
      const blob = await res.blob();
      const cd = res.headers.get("content-disposition") || "";
      const match = cd.match(/filename="([^"]+)"/);
      const ext = fmt === "json" ? "json" : fmt.startsWith("xlsx") ? "xlsx" : "csv";
      const filename = match ? match[1] : `${ev.case_id}_${ev.evaluation_id}.${ext}`;

      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      toast(`Đã tải xuống tệp ${filename}.`);
    } catch (err) {
      toast(getErrorMessage(err), true);
    }
  }

  // ===================== EVENT WIRING =====================
  function bindEvents(): void {
    $("tab-login").addEventListener("click", () => setAuthMode("login"));
    $("tab-register").addEventListener("click", () => setAuthMode("register"));
    $<HTMLFormElement>("auth-form").addEventListener("submit", (e) =>
      void handleAuthSubmit(e)
    );

    $("btn-theme-dash").addEventListener("click", toggleTheme);
    $("btn-theme-ws").addEventListener("click", toggleTheme);

    $("btn-logout-dash").addEventListener("click", async () => {
      try {
        await api("/api/auth/logout", { method: "POST" });
      } catch {
        // Ignore logout network error
      }
      logoutLocal();
    });

    $<HTMLInputElement>("dashboard-search").addEventListener("input", (e: Event) => {
      const target = e.target as HTMLInputElement;
      void loadDashboard(target.value.trim());
    });

    $("btn-create-article").addEventListener("click", async () => {
      try {
        const created = await api<ArticleDetail>("/api/articles", {
          method: "POST",
          json: { title: "Bài viết nông sản mới", product_type: "specialty_fruit" },
        });
        await openWorkspace(created.article_id);
      } catch (err) {
        toast(getErrorMessage(err), true);
      }
    });

    $("btn-load-sample-dash").addEventListener("click", async () => {
      try {
        const sampleId = state.samples.length ? state.samples[0].sample_id : "case_001";
        const created = await api<ArticleDetail>(
          `/api/articles/from-sample/${sampleId}`,
          { method: "POST" }
        );
        toast("Đã mở bài viết mẫu.");
        await openWorkspace(created.article_id);
      } catch (err) {
        toast(getErrorMessage(err), true);
      }
    });

    $("btn-back-dashboard").addEventListener("click", () => void loadDashboard());

    $<HTMLInputElement>("ws-title-input").addEventListener("blur", async () => {
      if (!state.currentArticle) return;
      const newTitle = $<HTMLInputElement>("ws-title-input").value.trim();
      if (!newTitle || newTitle === state.currentArticle.title) return;
      try {
        await api(`/api/articles/${state.currentArticle.article_id}`, {
          method: "PATCH",
          json: { title: newTitle },
        });
        state.currentArticle.title = newTitle;
      } catch (err) {
        toast(getErrorMessage(err), true);
      }
    });

    $<HTMLSelectElement>("ws-product-type").addEventListener("change", async () => {
      if (!state.currentArticle) return;
      const nextType = $<HTMLSelectElement>("ws-product-type").value;
      try {
        await api(`/api/articles/${state.currentArticle.article_id}`, {
          method: "PATCH",
          json: { product_type: nextType },
        });
        state.currentArticle.product_type = nextType;
        toast("Đã cập nhật nhóm sản phẩm.");
      } catch (err) {
        toast(getErrorMessage(err), true);
      }
    });

    $<HTMLTextAreaElement>("article-textarea").addEventListener("input", (e: Event) => {
      const target = e.target as HTMLTextAreaElement;
      state.workingText = target.value;
      renderUnsavedBanner();
    });

    $<HTMLTextAreaElement>("article-textarea").addEventListener("blur", async () => {
      if (state.currentArticle && !state.currentArticle.evaluations.length) {
        try {
          await persistInitialDraftIfNeeded();
        } catch {
          // Ignore autosave failure on blur
        }
      }
    });

    $("mode-btn-edit").addEventListener("click", () => setEditorMode("edit"));
    $("mode-btn-review").addEventListener("click", () => setEditorMode("review"));

    $("studio-tab-overview").addEventListener("click", () => setStudioTab("overview"));
    $("studio-tab-inspect").addEventListener("click", () => setStudioTab("inspect"));

    document
      .querySelectorAll<HTMLButtonElement>("#step-progress-bar .stepper-item")
      .forEach((btn) => {
        btn.addEventListener("click", () => {
          const target = Number(btn.dataset.step);
          if (target <= state.maxCompletedStep) {
            state.currentStep = target;
            renderRightPanel();
          }
        });
      });

    // File upload
    $<HTMLInputElement>("file-upload-input").addEventListener("change", async (e: Event) => {
      const input = e.target as HTMLInputElement;
      const files = Array.from(input.files || []);
      if (!files.length || !state.currentArticle) return;
      for (const file of files) {
        const fd = new FormData();
        fd.append("file", file);
        try {
          await api(`/api/articles/${state.currentArticle.article_id}/sources/upload`, {
            method: "POST",
            body: fd,
          });
          toast(`Đã nạp tài liệu nguồn: ${file.name}`);
        } catch (err) {
          toast(`Lỗi nạp ${file.name}: ${getErrorMessage(err)}`, true);
        }
      }
      input.value = "";
      await refreshCurrentArticle();
    });

    // Paste source modal
    $("btn-open-paste-source").addEventListener("click", () => {
      $<HTMLTextAreaElement>("paste-source-content").value = "";
      $("modal-paste-source").classList.remove("hidden");
    });

    $("btn-confirm-paste-source").addEventListener("click", async () => {
      if (!state.currentArticle) return;
      const filename =
        $<HTMLInputElement>("paste-source-name").value.trim() || "evidence.txt";
      const raw_text = $<HTMLTextAreaElement>("paste-source-content").value.trim();
      if (!raw_text) {
        toast("Vui lòng nhập nội dung bằng chứng.", true);
        return;
      }
      try {
        await api(`/api/articles/${state.currentArticle.article_id}/sources/text`, {
          method: "POST",
          json: { filename, raw_text },
        });
        $("modal-paste-source").classList.add("hidden");
        toast("Đã thêm nguồn bằng chứng.");
        await refreshCurrentArticle();
      } catch (err) {
        toast(getErrorMessage(err), true);
      }
    });

    // Evaluate & Re-evaluate
    $("btn-evaluate-main").addEventListener("click", () => void triggerEvaluate(false));
    $("btn-reevaluate").addEventListener("click", () => {
      const allowEmpty = (state.currentArticle?.sources.length ?? 0) === 0;
      void triggerEvaluate(allowEmpty);
    });
    $("btn-confirm-empty-eval").addEventListener("click", () => {
      $("modal-empty-evidence").classList.add("hidden");
      void triggerEvaluate(true);
    });

    // Save edit
    $("btn-save-edit").addEventListener("click", () => void saveEditedVersion(false));

    // Exports
    $("btn-export-json").addEventListener("click", () =>
      void exportCurrentEvaluation("json")
    );
    $("btn-export-xlsx").addEventListener("click", () =>
      void exportCurrentEvaluation("xlsx")
    );
    $("btn-export-xlsx-summary").addEventListener("click", () =>
      void exportCurrentEvaluation("xlsx_summary")
    );

    initColumnResizers();

    // Close modals
    document.querySelectorAll<HTMLElement>("[data-close-modal]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const modalId = btn.dataset.closeModal;
        if (modalId) $(modalId).classList.add("hidden");
      });
    });
  }

  // ===================== RESIZABLE 3-COLUMN WORKSPACE =====================
  function initColumnResizers(): void {
    const container = document.querySelector<HTMLElement>(".workspace-columns");
    const leftHandle = $opt("resizer-left");
    const rightHandle = $opt("resizer-right");
    if (!container || !leftHandle || !rightHandle) return;

    const savedLeft = localStorage.getItem("aqp_col_left");
    const savedRight = localStorage.getItem("aqp_col_right");
    if (savedLeft) container.style.setProperty("--col-left", `${savedLeft}px`);
    if (savedRight) container.style.setProperty("--col-right", `${savedRight}px`);

    function attachDrag(handle: HTMLElement, side: "left" | "right"): void {
      handle.addEventListener("mousedown", (e: MouseEvent) => {
        e.preventDefault();
        handle.classList.add("dragging");
        document.body.classList.add("resizing-cols");

        const rect = container!.getBoundingClientRect();
        const pad = 14;

        function onMove(ev: MouseEvent): void {
          const totalW = rect.width - pad * 2;
          const currentLeft =
            parseInt(getComputedStyle(container!).getPropertyValue("--col-left"), 10) ||
            280;
          const currentRight =
            parseInt(getComputedStyle(container!).getPropertyValue("--col-right"), 10) ||
            440;
          const minCenter = 320;

          if (side === "left") {
            const maxLeft = Math.max(
              200,
              Math.min(520, totalW - currentRight - minCenter - 20)
            );
            const nextLeft = Math.max(
              190,
              Math.min(maxLeft, Math.round(ev.clientX - rect.left - pad))
            );
            container!.style.setProperty("--col-left", `${nextLeft}px`);
            localStorage.setItem("aqp_col_left", String(nextLeft));
          } else {
            const maxRight = Math.max(
              280,
              Math.min(680, totalW - currentLeft - minCenter - 20)
            );
            const nextRight = Math.max(
              280,
              Math.min(maxRight, Math.round(rect.right - pad - ev.clientX))
            );
            container!.style.setProperty("--col-right", `${nextRight}px`);
            localStorage.setItem("aqp_col_right", String(nextRight));
          }
        }

        function onUp(): void {
          handle.classList.remove("dragging");
          document.body.classList.remove("resizing-cols");
          window.removeEventListener("mousemove", onMove);
          window.removeEventListener("mouseup", onUp);
        }

        window.addEventListener("mousemove", onMove);
        window.addEventListener("mouseup", onUp);
      });
    }

    attachDrag(leftHandle, "left");
    attachDrag(rightHandle, "right");
  }

  // ===================== BOOTSTRAP =====================
  async function init(): Promise<void> {
    const savedTheme = (localStorage.getItem("aqp_theme") || "light") as Theme;
    applyTheme(savedTheme);
    bindEvents();

    try {
      const [pts, samples] = await Promise.all([
        api<ProductTypeOption[]>("/api/meta/product-types"),
        api<BenchmarkSample[]>("/api/meta/benchmark-samples"),
      ]);
      state.productTypes = pts;
      state.samples = samples;

      const sel = $<HTMLSelectElement>("ws-product-type");
      sel.innerHTML = pts
        .map(
          (p) =>
            `<option value="${escHtml(p.product_type)}">${escHtml(p.display_name)}</option>`
        )
        .join("");
    } catch (err) {
      toast(`Lỗi tải cấu hình hệ thống: ${getErrorMessage(err)}`, true);
    }

    if (state.token) {
      try {
        state.user = await api<User>("/api/auth/me");
        await loadDashboard();
        return;
      } catch {
        logoutLocal();
      }
    }
    showView("view-auth");
  }

  void init();
})();
