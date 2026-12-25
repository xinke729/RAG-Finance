(() => {
  "use strict";

  function sourceLink(title) {
    const url = title.startsWith("M10") ? "https://jrj.sh.gov.cn/SCGK194/20261116/00d09e641a1148d5bdee81e3f0f483de.html" :
                title.startsWith("M11") ? "https://jrb.qingdao.gov.cn/jrdt/202612/t20261216_10801335.shtml" : null;
    if (!url) return document.createTextNode("清禾贷业务样例 · 2026 年 12 月起适用");
    const link = document.createElement("a");
    link.href = url;
    link.textContent = "查看金融统计数据报告 ↗";
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    return link;
  }

  const VIEW_TITLES = {
    home: "智能客户服务",
    chat: "智能客服对话",
    library: "服务指南",
    profile: "个人中心"
  };

  const USERNAME_RE = /^[A-Za-z0-9_]{3,24}$/;

  const state = {
    currentView: "home",
    user: null, // { username } | null
    authMode: "login", // "login" | "register"
    asking: false,
    messages: [], // [{ role, text, refs, time, error }]
    library: [], // [{ title, sections: [{ section, text }] }]
    libraryLoaded: false,
    selectedDocTitle: "__ALL__",
    libraryQuery: "",
    history: [], // [{ id, question, answer, refs, created }]
    historyLoaded: false,
    activeSource: null, // { title, section, text }
    confirmCallback: null
  };

  const $ = (id) => document.getElementById(id);

  // ==================== 通用工具 ====================
  async function apiRequest(url, options = {}) {
    const fetchOptions = {
      credentials: "same-origin",
      headers: {
        Accept: "application/json",
        ...(options.body ? { "Content-Type": "application/json" } : {}),
        ...(options.headers || {})
      },
      ...options
    };

    let response;
    try {
      response = await fetch(url, fetchOptions);
    } catch {
      const err = new Error("网络连接异常，请稍后重试");
      err.status = 0;
      throw err;
    }

    let data = null;
    const contentType = response.headers.get("content-type") || "";
    if (contentType.includes("application/json")) {
      try {
        data = await response.json();
      } catch {
        data = null;
      }
    }

    if (!response.ok) {
      const detail =
        data && typeof data.detail === "string" && data.detail.trim()
          ? data.detail.trim()
          : `请求失败（${response.status}）`;
      const err = new Error(detail);
      err.status = response.status;
      throw err;
    }

    return data;
  }

  function showToast(message, isError = false) {
    const container = $("toast-container");
    if (!container) return;
    const el = document.createElement("div");
    el.className = isError ? "toast is-error" : "toast";
    el.textContent = message;
    container.appendChild(el);
    window.setTimeout(() => {
      el.remove();
    }, 2800);
  }

  function formatUtcTime(isoString) {
    if (!isoString || typeof isoString !== "string") return "";
    const hasZone = /([zZ]|[+-]\d{2}:?\d{2})$/.test(isoString);
    const normalized = hasZone ? isoString : `${isoString}Z`;
    const date = new Date(normalized);
    if (Number.isNaN(date.getTime())) return isoString;

    const pad = (n) => String(n).padStart(2, "0");
    return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(
      date.getHours()
    )}:${pad(date.getMinutes())}`;
  }

  function formatNowClock() {
    const now = new Date();
    const pad = (n) => String(n).padStart(2, "0");
    return `${pad(now.getHours())}:${pad(now.getMinutes())}`;
  }

  function normalizeRefs(rawRefs) {
    if (!Array.isArray(rawRefs)) return [];
    return rawRefs
      .filter((item) => item && typeof item === "object")
      .map((item) => ({
        title: typeof item.title === "string" && item.title.trim() ? item.title.trim() : "清禾银行样例条款",
        section: typeof item.section === "string" && item.section.trim() ? item.section.trim() : "相关条款",
        text: typeof item.text === "string" ? item.text.trim() : ""
      }));
  }

  function createRefListElement(refs) {
    const list = document.createElement("div");
    list.className = "ref-list";
    refs.forEach((ref, idx) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "ref-chip";
      btn.title = `${ref.title} · ${ref.section}`;

      const badge = document.createElement("span");
      badge.className = "ref-chip-index";
      badge.textContent = String(idx + 1);

      const label = document.createElement("span");
      label.className = "ref-chip-label";
      label.textContent = ref.title.replace(/^[CM]\d+-/, "");

      btn.appendChild(badge);
      btn.appendChild(label);
      btn.addEventListener("click", () => openSourceModal(ref));
      list.appendChild(btn);
    });
    return list;
  }

  // ==================== 视图导航 ====================
  function switchView(viewName) {
    if (!VIEW_TITLES[viewName]) return;
    state.currentView = viewName;

    document.querySelectorAll(".view").forEach((section) => {
      const active = section.id === `view-${viewName}`;
      section.classList.toggle("is-active", active);
    });

    document.querySelectorAll("[data-nav]").forEach((btn) => {
      if (btn.id === "desktop-user-btn" || btn.id === "mobile-user-btn" || btn.classList.contains("link-btn")) {
        return;
      }
      const active = btn.dataset.nav === viewName;
      btn.classList.toggle("is-active", active);
      if (active) {
        btn.setAttribute("aria-current", "page");
      } else {
        btn.removeAttribute("aria-current");
      }
    });

    const mobileTitle = $("mobile-view-title");
    if (mobileTitle) {
      mobileTitle.textContent = VIEW_TITLES[viewName];
    }

    if (viewName === "library" && !state.libraryLoaded) {
      loadLibrary();
    }

    if (viewName === "profile" && state.user && !state.historyLoaded) {
      loadHistory();
    }

    if (viewName !== "chat") {
      window.scrollTo({ top: 0, behavior: "instant" });
    }
  }

  // ==================== 健康状态 ====================
  async function loadHealth() {
    const statusText = $("health-status-text");
    const docsEl = $("health-docs-count");
    const sectionsEl = $("health-sections-count");
    const dot = $("health-dot");

    try {
      const data = await apiRequest("/api/health");
      if (statusText) statusText.textContent = "在线就绪";
      if (docsEl) docsEl.textContent = typeof data.documents === "number" ? `${data.documents} 份` : "--";
      if (sectionsEl) sectionsEl.textContent = typeof data.sections === "number" ? `${data.sections} 条` : "--";
      if (dot) {
        dot.classList.add("is-online");
        dot.classList.remove("is-offline");
      }
    } catch {
      if (statusText) statusText.textContent = "待连接";
      if (dot) {
        dot.classList.remove("is-online");
        dot.classList.add("is-offline");
      }
    }
  }

  // ==================== 用户会话 ====================
  function updateUserUI() {
    const user = state.user;
    const isLoggedIn = Boolean(user && user.username);

    const desktopName = $("desktop-user-name");
    const desktopSub = $("desktop-user-sub");
    const desktopAvatar = $("desktop-user-avatar");
    const mobileLabel = $("mobile-user-label");
    const mobileDot = $("mobile-user-dot");

    if (isLoggedIn) {
      const initial = user.username.slice(0, 1).toUpperCase();
      if (desktopName) desktopName.textContent = user.username;
      if (desktopSub) desktopSub.textContent = "已登录 · 查看咨询历史";
      if (desktopAvatar) desktopAvatar.textContent = initial;
      if (mobileLabel) mobileLabel.textContent = user.username;
      if (mobileDot) mobileDot.classList.add("is-authed");

      $("profile-guest-view").hidden = true;
      $("profile-user-view").hidden = false;
      $("profile-username").textContent = user.username;
      $("profile-avatar").textContent = initial;
    } else {
      if (desktopName) desktopName.textContent = "未登录";
      if (desktopSub) desktopSub.textContent = "点击登录保存咨询记录";
      if (desktopAvatar) desktopAvatar.textContent = "客";
      if (mobileLabel) mobileLabel.textContent = "登录 / 注册";
      if (mobileDot) mobileDot.classList.remove("is-authed");

      $("profile-guest-view").hidden = false;
      $("profile-user-view").hidden = true;
    }
  }

  const authChannel = new BroadcastChannel("qinghe-session");
  authChannel.onmessage = () => location.reload();
  window.addEventListener("pageshow", event => { if (event.persisted) location.reload(); });

  async function checkSession() {
    try {
      const data = await apiRequest("/api/me");
      if (data && data.username) {
        state.user = { username: data.username };
      } else {
        resetConversation();
        state.user = null;
      }
    } catch {
      resetConversation();
      state.user = null;
    }
    updateUserUI();
    if (state.user) {
      loadHistory(true);
    }
  }

  function setAuthMode(mode) {
    state.authMode = mode;
    const isLogin = mode === "login";

    $("auth-tab-login").classList.toggle("is-active", isLogin);
    $("auth-tab-login").setAttribute("aria-selected", String(isLogin));
    $("auth-tab-register").classList.toggle("is-active", !isLogin);
    $("auth-tab-register").setAttribute("aria-selected", String(!isLogin));

    $("auth-password").setAttribute("autocomplete", isLogin ? "current-password" : "new-password");
    $("auth-submit-btn").textContent = isLogin ? "立即登录" : "创建账号并登录";
    $("auth-hint").textContent = isLogin
      ? "输入已注册的用户名与密码登录；新用户可切换至“新用户注册”创建账号。"
      : "用户名需为 3-24 位英文字母、数字或下划线，密码长度需为 8-72 位。";

    const errBox = $("auth-error");
    errBox.hidden = true;
    errBox.textContent = "";
  }

  async function handleAuthSubmit(event) {
    event.preventDefault();
    const usernameInput = $("auth-username");
    const passwordInput = $("auth-password");
    const submitBtn = $("auth-submit-btn");
    const errBox = $("auth-error");

    const username = usernameInput.value.trim();
    const password = passwordInput.value;

    errBox.hidden = true;
    errBox.textContent = "";

    if (!USERNAME_RE.test(username)) {
      errBox.textContent = "用户名须为 3-24 位英文字母、数字或下划线";
      errBox.hidden = false;
      usernameInput.focus();
      return;
    }

    if (password.length < 8 || password.length > 72) {
      errBox.textContent = "密码长度须为 8-72 位";
      errBox.hidden = false;
      passwordInput.focus();
      return;
    }

    submitBtn.disabled = true;
    const originalText = submitBtn.textContent;
    submitBtn.textContent = state.authMode === "login" ? "正在登录..." : "正在注册...";

    try {
      const endpoint = state.authMode === "login" ? "/api/login" : "/api/register";
      const data = await apiRequest(endpoint, {
        method: "POST",
        body: JSON.stringify({ username, password })
      });

      resetConversation();
      authChannel.postMessage("changed");
      state.user = { username: data.username || username };
      state.historyLoaded = false;
      passwordInput.value = "";
      updateUserUI();
      showToast(state.authMode === "login" ? "登录成功" : "注册成功，已自动登录");
      await loadHistory();
    } catch (err) {
      errBox.textContent = err.message || "操作失败，请检查输入信息";
      errBox.hidden = false;
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = originalText;
    }
  }

  function resetConversation() {
    activeStream?.abort();
    closeSourceModal();
    state.messages = [];
    state.history = [];
    $("chat-input").value = "";
    $("home-quick-input").value = "";
    renderChatMessages();
    updateCharCounter();
  }

  async function handleLogout() {
    const btn = $("btn-logout");
    btn.disabled = true;
    try {
      await apiRequest("/api/logout", { method: "POST" });
      resetConversation();
      state.user = null;
      state.history = [];
      state.historyLoaded = false;
      updateUserUI();
      renderHistory();
      authChannel.postMessage("changed");
      showToast("已安全退出登录");
    } catch (err) {
      showToast(err.message || "退出失败，请重试", true);
    } finally {
      btn.disabled = false;
    }
  }

  // ==================== 智能客服对话 ====================
  function scrollChatToBottom() {
    const scroller = $("chat-scroll");
    if (!scroller) return;
    window.requestAnimationFrame(() => {
      scroller.scrollTop = scroller.scrollHeight;
    });
  }

  function renderChatMessages() {
    const container = $("chat-messages");
    const welcome = $("chat-welcome");
    if (!container || !welcome) return;

    welcome.hidden = state.messages.length > 0;
    container.innerHTML = "";

    state.messages.forEach((msg) => {
      const row = document.createElement("div");
      row.className = `msg-row ${msg.role === "user" ? "is-user" : "is-assistant"}${msg.error ? " is-error" : ""}`;

      const meta = document.createElement("div");
      meta.className = "msg-meta";
      meta.textContent = `${msg.role === "user" ? "我" : "清禾智能客服"} · ${msg.time}`;
      row.appendChild(meta);

      const bubble = document.createElement("div");
      bubble.className = "msg-bubble";

      if (msg.loading) {
        const dots = document.createElement("div");
        dots.className = "typing-dots";
        dots.setAttribute("aria-label", "正在检索样例条款并生成回复");
        dots.innerHTML = "<span></span><span></span><span></span>";
        bubble.appendChild(dots);
      } else {
        const textNode = document.createElement("div");
        textNode.textContent = msg.text;
        bubble.appendChild(textNode);

        if (msg.role === "assistant" && !msg.error) {
          if (msg.refs && msg.refs.length > 0) {
            const refsWrap = document.createElement("div");
            refsWrap.className = "msg-refs";

            const refsTitle = document.createElement("div");
            refsTitle.className = "msg-refs-label";
            refsTitle.textContent = `参考资料（${msg.refs.length} 项，点击查看原文）`;
            refsWrap.appendChild(refsTitle);
            refsWrap.appendChild(createRefListElement(msg.refs));
            bubble.appendChild(refsWrap);
          }

          const foot = document.createElement("div");
          foot.className = "msg-footnote";
          foot.textContent = "本服务仅提供咨询，不办理实际交易。";
          bubble.appendChild(foot);
        }
      }

      row.appendChild(bubble);
      container.appendChild(row);
    });

    scrollChatToBottom();
  }

  function updateCharCounter() {
    const input = $("chat-input");
    const counter = $("chat-char-count");
    if (!input || !counter) return;

    const len = input.value.length;
    counter.textContent = `${len} / 300`;
    counter.classList.toggle("is-limit", len >= 300);

    input.style.height = "auto";
    input.style.height = `${Math.min(input.scrollHeight, 120)}px`;
  }

  function setChatError(msg) {
    const box = $("chat-error");
    if (!box) return;
    if (msg) {
      box.textContent = msg;
      box.hidden = false;
    } else {
      box.textContent = "";
      box.hidden = true;
    }
  }

  let activeStream;
  async function streamAnswer(question, pending) {
    const controller = new AbortController();
    activeStream = controller;
    const response = await fetch("/api/ask", {
      method: "POST",
      headers: {"Content-Type":"application/json", Accept:"text/event-stream"},
      body: JSON.stringify({question}),
      signal: AbortSignal.any([controller.signal, AbortSignal.timeout(15000)])
    });
    if (!response.ok) throw new Error((await response.json()).detail || "咨询暂不可用，请重试");
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    const data = {refs: [], answer: ""};
    let buffer = "";
    while (true) {
      const chunk = await reader.read();
      if (chunk.done) throw new Error("连接已断开，请重试");
      buffer += chunk.value;
      const events = buffer.split("\n\n");
      buffer = events.pop();
      for (const event of events) {
        if (!event.startsWith("data: ")) continue;
        const item = JSON.parse(event.slice(6));
        if (item.refs) data.refs = item.refs;
        if (item.delta) {
          data.answer += item.delta;
          pending.loading = false;
          pending.text = data.answer;
          renderChatMessages();
        }
        if (item.done) return data;
      }
    }
  }

  async function askQuestion(rawQuestion) {
    if (state.asking) return;

    let question = rawQuestion.trim();
    // A month-only follow-up reuses only the preceding public indicator.
    const previous = state.messages.at(-1)?.refs?.[0];
    const month = question.match(/^(?:那|那么|换成)?(10月|11月|十月|十一月)(?:呢|的呢|怎么样)?[?？]?$/);
    if (month && previous?.title.startsWith("M")) {
      question = month[1] + " · " + previous.section.split(" · ").at(-1);
    }
    setChatError("");

    if (!question) {
      setChatError("请输入您想咨询的问题");
      return;
    }
    if (question.length > 300) {
      setChatError("单次咨询问题请控制在 300 字以内");
      return;
    }

    state.asking = true;
    const submitBtn = $("chat-submit-btn");
    const chatInput = $("chat-input");
    submitBtn.textContent = "停止";

    state.messages.push({
      role: "user",
      text: question,
      refs: [],
      time: formatNowClock()
    });

    const pendingMsg = {
      role: "assistant",
      text: "",
      refs: [],
      time: formatNowClock(),
      loading: true
    };
    state.messages.push(pendingMsg);
    renderChatMessages();

    if (chatInput) {
      chatInput.value = "";
      updateCharCounter();
    }

    try {
      const data = await streamAnswer(question, pendingMsg);
      pendingMsg.loading = false;
      pendingMsg.text =
        data && typeof data.answer === "string" && data.answer.trim()
          ? data.answer.trim()
          : "暂未检索到对应样例条款说明，请尝试更换关键词重新提问。";
      pendingMsg.refs = normalizeRefs(data && data.refs);
      pendingMsg.time = formatNowClock();

      if (state.user) {
        state.historyLoaded = false;
      }
    } catch (err) {
      pendingMsg.loading = false;
      pendingMsg.error = true;
      pendingMsg.text = err.name === "AbortError" ? "已停止接收" : "连接中断，请重新发送问题。";
      pendingMsg.time = formatNowClock();
    } finally {
      state.asking = false;
      submitBtn.textContent = "发送";
      activeStream = null;
      renderChatMessages();
    }
  }

  function triggerGuidedQuestion(questionText) {
    switchView("chat");
    askQuestion(questionText);
  }

  // ==================== 知识库 ====================
  async function loadLibrary() {
    const container = $("library-sections-container");
    const badge = $("library-count-badge");
    if (container) {
      container.innerHTML = '<div class="state-box">正在加载样例条款库...</div>';
    }

    try {
      const data = await apiRequest("/api/library");
      state.library = Array.isArray(data)
        ? data.map((doc) => ({
            title: typeof doc.title === "string" ? doc.title : "未命名文档",
            sections: Array.isArray(doc.sections)
              ? doc.sections.map((sec) => ({
                  section: typeof sec.section === "string" ? sec.section : "条款正文",
                  text: typeof sec.text === "string" ? sec.text : ""
                }))
              : []
          }))
        : [];
      state.libraryLoaded = true;

      const totalSections = state.library.reduce((sum, d) => sum + d.sections.length, 0);
      if (badge) {
        badge.textContent = `${state.library.length} 份文档 · ${totalSections} 条`;
      }
      renderLibrary();
    } catch (err) {
      if (badge) badge.textContent = "加载失败";
      if (container) {
        container.innerHTML = "";
        const box = document.createElement("div");
        box.className = "state-box";
        const msg = document.createElement("div");
        msg.textContent = err.message || "样例条款库加载失败";
        const retryBtn = document.createElement("button");
        retryBtn.type = "button";
        retryBtn.className = "btn btn-outline btn-sm";
        retryBtn.style.marginTop = "12px";
        retryBtn.textContent = "重新加载";
        retryBtn.addEventListener("click", loadLibrary);
        box.appendChild(msg);
        box.appendChild(retryBtn);
        container.appendChild(box);
      }
    }
  }

  function renderLibrary(highlightTarget = null) {
    const docListEl = $("library-doc-list");
    const contentEl = $("library-sections-container");
    if (!docListEl || !contentEl) return;

    const query = state.libraryQuery.trim().toLowerCase();

    // 渲染文档目录
    docListEl.innerHTML = "";
    const allCount = state.library.reduce((sum, d) => sum + d.sections.length, 0);
    const tabs = [
      { title: "__ALL__", label: "全部文档", count: allCount },
      ...state.library.map((d) => ({ title: d.title, label: d.title.replace(/^[CM]\d+-/, ""), count: d.sections.length }))
    ];

    tabs.forEach((tab) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `doc-tab${state.selectedDocTitle === tab.title ? " is-active" : ""}`;

      const nameSpan = document.createElement("span");
      nameSpan.textContent = tab.label;

      const countSpan = document.createElement("span");
      countSpan.className = "doc-tab-count";
      countSpan.textContent = String(tab.count);

      btn.appendChild(nameSpan);
      btn.appendChild(countSpan);
      btn.addEventListener("click", () => {
        state.selectedDocTitle = tab.title;
        renderLibrary();
      });
      docListEl.appendChild(btn);
    });

    // 筛选文档与条款
    const docsToShow = state.library
      .filter((doc) => state.selectedDocTitle === "__ALL__" || doc.title === state.selectedDocTitle)
      .map((doc) => {
        if (!query) return doc;
        const docTitleMatch = doc.title.toLowerCase().includes(query);
        const matchedSections = doc.sections.filter(
          (sec) =>
            docTitleMatch ||
            sec.section.toLowerCase().includes(query) ||
            sec.text.toLowerCase().includes(query)
        );
        return { ...doc, sections: matchedSections };
      })
      .filter((doc) => doc.sections.length > 0);

    contentEl.innerHTML = "";

    if (docsToShow.length === 0) {
      const empty = document.createElement("div");
      empty.className = "state-box";
      empty.textContent = query ? `未找到包含“${state.libraryQuery.trim()}”的样例条款` : "暂无可展示的样例条款内容";
      contentEl.appendChild(empty);
      return;
    }

    let scrollTargetEl = null;

    docsToShow.forEach((doc) => {
      const block = document.createElement("article");
      block.className = "library-doc-block";

      const header = document.createElement("div");
      header.className = "library-doc-header";

      const heading = document.createElement("h3");
      heading.className = "library-doc-heading";
      heading.textContent = doc.title.replace(/^[CM]\d+-/, "");

      const badge = document.createElement("span");
      badge.className = "count-pill";
      badge.textContent = `${doc.sections.length} 项条款`;

      header.appendChild(heading);
      header.appendChild(badge);
      block.appendChild(header);
      const source = document.createElement("small");
      source.append(sourceLink(doc.title));
      block.append(source);

      doc.sections.forEach((sec) => {
        const card = document.createElement("div");
        card.className = "section-card";

        const isTarget =
          highlightTarget &&
          doc.title === highlightTarget.title &&
          sec.section === highlightTarget.section;
        if (isTarget) {
          card.classList.add("is-highlighted");
          scrollTargetEl = card;
        }

        const cardHead = document.createElement("div");
        cardHead.className = "section-card-head";

        const secTitle = document.createElement("h4");
        secTitle.className = "section-card-title";
        secTitle.textContent = sec.section;

        const askBtn = document.createElement("button");
        askBtn.type = "button";
        askBtn.className = "section-ask-btn";
        askBtn.textContent = "就此提问";
        askBtn.addEventListener("click", () => {
          triggerGuidedQuestion(sec.section.replace(/^C\d+\.\d+ /, ""));
        });

        cardHead.appendChild(secTitle);
        cardHead.appendChild(askBtn);

        const secText = document.createElement("p");
        secText.className = "section-card-text";
        secText.textContent = sec.text;

        card.appendChild(cardHead);
        card.appendChild(secText);
        block.appendChild(card);
      });

      contentEl.appendChild(block);
    });

    if (scrollTargetEl) {
      window.setTimeout(() => {
        scrollTargetEl.scrollIntoView({ behavior: "smooth", block: "center" });
      }, 60);
    }
  }

  // ==================== 咨询历史 ====================
  async function loadHistory(silent = false) {
    if (!state.user) return;
    const listEl = $("history-list");
    if (!silent && listEl) {
      listEl.innerHTML = '<div class="state-box">正在加载咨询历史...</div>';
    }

    try {
      const owner = state.user;
      const data = await apiRequest("/api/history");
      if (owner !== state.user) return;
      state.history = Array.isArray(data) ? data : [];
      state.historyLoaded = true;
      renderHistory();
    } catch (err) {
      if (err.status === 401) {
        resetConversation();
        state.user = null;
        state.history = [];
        state.historyLoaded = false;
        updateUserUI();
        return;
      }
      if (!silent && listEl) {
        listEl.innerHTML = "";
        const box = document.createElement("div");
        box.className = "state-box";
        box.textContent = err.message || "历史记录加载失败";
        listEl.appendChild(box);
      }
    }
  }

  function renderHistory() {
    const listEl = $("history-list");
    const countEl = $("history-count");
    const clearBtn = $("btn-clear-history");
    if (!listEl || !countEl) return;

    countEl.textContent = `${state.history.length} 条记录`;
    if (clearBtn) {
      clearBtn.disabled = state.history.length === 0;
    }

    listEl.innerHTML = "";

    if (state.history.length === 0) {
      const empty = document.createElement("div");
      empty.className = "state-box";

      const title = document.createElement("div");
      title.textContent = "暂无个人咨询历史";

      const desc = document.createElement("p");
      desc.textContent = "在智能客服中发起业务规则提问后，系统将在此为您自动留存。";

      const goBtn = document.createElement("button");
      goBtn.type = "button";
      goBtn.className = "btn btn-primary btn-sm";
      goBtn.textContent = "前往智能客服";
      goBtn.addEventListener("click", () => switchView("chat"));

      empty.appendChild(title);
      empty.appendChild(desc);
      empty.appendChild(goBtn);
      listEl.appendChild(empty);
      return;
    }

    state.history.forEach((item) => {
      const card = document.createElement("article");
      card.className = "history-card";

      const top = document.createElement("div");
      top.className = "history-card-top";

      const timeEl = document.createElement("time");
      timeEl.className = "history-time";
      timeEl.textContent = formatUtcTime(item.created);

      const askAgainBtn = document.createElement("button");
      askAgainBtn.type = "button";
      askAgainBtn.className = "link-btn";
      askAgainBtn.textContent = "再次咨询";
      askAgainBtn.addEventListener("click", () => {
        if (item.question) {
          triggerGuidedQuestion(item.question);
        }
      });

      top.appendChild(timeEl);
      top.appendChild(askAgainBtn);

      const qEl = document.createElement("h4");
      qEl.className = "history-q";
      qEl.textContent = item.question || "";

      const aEl = document.createElement("p");
      aEl.className = "history-a";
      aEl.textContent = item.answer || "";

      card.appendChild(top);
      card.appendChild(qEl);
      card.appendChild(aEl);

      const refs = normalizeRefs(item.refs);
      if (refs.length > 0) {
        const refsWrap = document.createElement("div");
        refsWrap.className = "history-refs";

        const label = document.createElement("div");
        label.className = "msg-refs-label";
        label.textContent = `引用资料（${refs.length} 项）`;
        refsWrap.appendChild(label);
        refsWrap.appendChild(createRefListElement(refs));
        card.appendChild(refsWrap);
      }

      listEl.appendChild(card);
    });
  }

  async function clearAllHistory() {
    try {
      await apiRequest("/api/history", { method: "DELETE" });
      state.history = [];
      renderHistory();
      showToast("个人咨询历史已全部清空");
    } catch (err) {
      if (err.status === 401) {
        resetConversation();
        state.user = null;
        updateUserUI();
      }
      showToast(err.message || "清空历史记录失败", true);
    }
  }

  // ==================== 来源详情弹窗 & 确认弹窗 ====================
  function openSourceModal(ref) {
    state.activeSource = ref;
    $("source-modal-title").textContent = ref.title.replace(/^[CM]\d+-/, "");
    $("source-modal-section").textContent = ref.section;
    $("source-modal-text").textContent = ref.text || "该条款暂无附带正文摘录，您可前往知识库查阅完整制度。";
    document.querySelector(".source-modal-note").replaceChildren(sourceLink(ref.title));
    $("source-modal").hidden = false;
  }

  function closeSourceModal() {
    $("source-modal").hidden = true;
    state.activeSource = null;
  }

  async function gotoSourceInLibrary() {
    const target = state.activeSource ? { ...state.activeSource } : null;
    closeSourceModal();
    switchView("library");

    state.libraryQuery = "";
    const searchInput = $("library-search");
    if (searchInput) searchInput.value = "";
    const clearBtn = $("library-search-clear");
    if (clearBtn) clearBtn.hidden = true;

    if (!state.libraryLoaded) {
      await loadLibrary();
    }

    if (target) {
      const hasDoc = state.library.some((doc) => doc.title === target.title);
      state.selectedDocTitle = hasDoc ? target.title : "__ALL__";
      renderLibrary(target);
    }
  }

  function openConfirmModal(title, desc, okText, onConfirm) {
    $("confirm-modal-title").textContent = title;
    $("confirm-modal-desc").textContent = desc;
    $("confirm-modal-ok").textContent = okText;
    state.confirmCallback = onConfirm;
    $("confirm-modal").hidden = false;
  }

  function closeConfirmModal() {
    $("confirm-modal").hidden = true;
    state.confirmCallback = null;
  }

  // ==================== 事件绑定与初始化 ====================
  function bindEvents() {
    // 导航切换
    document.querySelectorAll("[data-nav]").forEach((el) => {
      el.addEventListener("click", () => {
        switchView(el.dataset.nav);
      });
    });

    // 首页快捷提问框
    const homeForm = $("home-quick-form");
    if (homeForm) {
      homeForm.addEventListener("submit", (event) => {
        event.preventDefault();
        const input = $("home-quick-input");
        const text = input.value.trim();
        if (!text) {
          switchView("chat");
          $("chat-input").focus();
          return;
        }
        input.value = "";
        triggerGuidedQuestion(text);
      });
    }

    // 首页四个服务入口（引导问答）
    document.querySelectorAll("[data-service-prompt]").forEach((card) => {
      card.addEventListener("click", () => {
        triggerGuidedQuestion(card.dataset.servicePrompt);
      });
    });

    // 热门问题与对话欢迎问题
    document.querySelectorAll("[data-ask-prompt]").forEach((btn) => {
      btn.addEventListener("click", () => {
        triggerGuidedQuestion(btn.dataset.askPrompt);
      });
    });

    // 客服表单与输入
    const chatInput = $("chat-input");
    const chatForm = $("chat-form");
    if (chatInput) {
      chatInput.addEventListener("input", () => {
        setChatError("");
        updateCharCounter();
      });
      chatInput.addEventListener("keydown", (event) => {
        if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
          event.preventDefault();
          chatForm.requestSubmit();
        }
      });
    }

    if (chatForm) {
      chatForm.addEventListener("submit", (event) => {
        event.preventDefault();
        if (state.asking) activeStream?.abort();
        else askQuestion(chatInput.value);
      });
    }

    const clearChatBtn = $("btn-clear-chat");
    if (clearChatBtn) {
      clearChatBtn.addEventListener("click", () => {
        if (state.messages.length === 0) return;
        state.messages = [];
        setChatError("");
        renderChatMessages();
        showToast("已清空当前会话屏幕");
      });
    }

    // 知识库搜索
    const libSearch = $("library-search");
    const libClear = $("library-search-clear");
    if (libSearch) {
      libSearch.addEventListener("input", () => {
        state.libraryQuery = libSearch.value;
        if (libClear) libClear.hidden = !libSearch.value;
        renderLibrary();
      });
    }
    if (libClear) {
      libClear.addEventListener("click", () => {
        libSearch.value = "";
        state.libraryQuery = "";
        libClear.hidden = true;
        renderLibrary();
        libSearch.focus();
      });
    }

    // 登录与注册
    document.querySelectorAll("[data-auth-mode]").forEach((tab) => {
      tab.addEventListener("click", () => {
        setAuthMode(tab.dataset.authMode);
      });
    });

    const authForm = $("auth-form");
    if (authForm) {
      authForm.addEventListener("submit", handleAuthSubmit);
    }

    const logoutBtn = $("btn-logout");
    if (logoutBtn) {
      logoutBtn.addEventListener("click", handleLogout);
    }

    const refreshHistoryBtn = $("btn-refresh-history");
    if (refreshHistoryBtn) {
      refreshHistoryBtn.addEventListener("click", () => loadHistory(false));
    }

    const clearHistoryBtn = $("btn-clear-history");
    if (clearHistoryBtn) {
      clearHistoryBtn.addEventListener("click", () => {
        if (state.history.length === 0) return;
        openConfirmModal(
          "清空全部咨询历史",
          "清空后将永久删除您名下的所有问答留存记录，且无法恢复。确认继续吗？",
          "确认清空",
          clearAllHistory
        );
      });
    }

    // 来源详情弹窗
    $("source-modal-backdrop").addEventListener("click", closeSourceModal);
    $("source-modal-close").addEventListener("click", closeSourceModal);
    $("source-modal-ok").addEventListener("click", closeSourceModal);
    $("source-modal-goto-lib").addEventListener("click", gotoSourceInLibrary);

    // 确认弹窗
    $("confirm-modal-backdrop").addEventListener("click", closeConfirmModal);
    $("confirm-modal-cancel").addEventListener("click", closeConfirmModal);
    $("confirm-modal-ok").addEventListener("click", async () => {
      const cb = state.confirmCallback;
      closeConfirmModal();
      if (typeof cb === "function") {
        await cb();
      }
    });

    // ESC 关闭弹窗
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        if (!$("source-modal").hidden) closeSourceModal();
        if (!$("confirm-modal").hidden) closeConfirmModal();
      }
    });
  }

  function init() {
    bindEvents();
    updateCharCounter();
    renderChatMessages();
    loadHealth();
    checkSession();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
