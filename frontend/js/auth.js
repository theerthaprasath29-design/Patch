(() => {
  const config = window.PATCH_SUPABASE_CONFIG || {};
  const signInPath = "/signin.html";
  const publicPages = ["/landing.html"];
  const isPublicPage = () => publicPages.includes(window.location.pathname);
  let supabaseClient;
  let currentSession = null;

  function safeNext(value) {
    if (typeof value !== "string" || !value.startsWith("/") || value.startsWith("//") || value.includes("\\")) {
      return "/discover.html";
    }

    const url = new URL(value, window.location.origin);
    if (url.origin !== window.location.origin || url.pathname === signInPath) {
      return "/discover.html";
    }
    return `${url.pathname}${url.search}${url.hash}`;
  }

  function showAuthError(message) {
    const banner = document.getElementById("statusBanner");
    if (banner) {
      banner.textContent = message;
      banner.className = "status-banner error";
      return;
    }

    const renderError = () => {
      let errorPanel = document.getElementById("patchAuthError");
      if (!errorPanel) {
        errorPanel = document.createElement("div");
        errorPanel.id = "patchAuthError";
        errorPanel.setAttribute("role", "alert");
        errorPanel.style.cssText = "position:fixed;z-index:9999;top:12px;left:12px;right:12px;padding:14px;border:1px solid #ef4444;border-radius:10px;background:#fff;color:#991b1b;font:600 14px sans-serif";
        (document.body || document.documentElement).appendChild(errorPanel);
      }
      errorPanel.textContent = message;
    };

    if (!document.body) {
      document.addEventListener("DOMContentLoaded", renderError, { once: true });
      return;
    }

    renderError();
  }

  function redirectToSignIn() {
    if (window.location.pathname === signInPath) return;
    const requestedPage = `${window.location.pathname}${window.location.search}${window.location.hash}`;
    window.location.replace(`${signInPath}?next=${encodeURIComponent(safeNext(requestedPage))}`);
  }

  function redirectAfterSignIn() {
    const params = new URLSearchParams(window.location.search);
    const requestedPage = params.get("next") || sessionStorage.getItem("patch_auth_next");
    sessionStorage.removeItem("patch_auth_next");
    window.location.replace(safeNext(requestedPage));
  }

  async function initialize() {
    const searchParams = new URLSearchParams(window.location.search);
    const hashParams = new URLSearchParams(window.location.hash.replace(/^#/, ""));
    const callbackError =
      searchParams.get("error_description") ||
      searchParams.get("error") ||
      hashParams.get("error_description") ||
      hashParams.get("error");
    const hasAuthCallback = [searchParams, hashParams].some((params) =>
      ["code", "access_token", "error", "error_description", "error_code"].some((key) => params.has(key))
    );
    if (window.location.pathname === signInPath && callbackError) {
      showAuthError(`Google sign-in failed: ${callbackError}`);
    }

    if (!config.url || !config.key) {
      throw new Error("Supabase is not configured. Set SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY on the server.");
    }
    if (!window.supabase || typeof window.supabase.createClient !== "function") {
      throw new Error("The Supabase client could not be loaded. Check the browser connection and try again.");
    }

    supabaseClient = window.supabase.createClient(config.url, config.key, {
      auth: {
        persistSession: true,
        autoRefreshToken: true,
        detectSessionInUrl: true,
      },
    });

    const nativeFetch = window.fetch.bind(window);
    window.fetch = async (input, init = {}) => {
      const requestUrl = new URL(input instanceof Request ? input.url : String(input), window.location.href);
      if (requestUrl.origin !== window.location.origin || !requestUrl.pathname.startsWith("/api/")) {
        return nativeFetch(input, init);
      }

      const { data: sessionData, error: sessionError } = await supabaseClient.auth.getSession();
      if (sessionError) {
        showAuthError(`Could not restore your sign-in session: ${sessionError.message}`);
        return new Response(JSON.stringify({ detail: "Could not restore your sign-in session." }), {
          status: 503,
          headers: { "Content-Type": "application/json" },
        });
      }

      const session = sessionData.session;
      if (!session?.access_token) {
        if (isPublicPage()) return nativeFetch(input, init);
        redirectToSignIn();
        return new Response(JSON.stringify({ detail: "Sign in is required." }), {
          status: 401,
          headers: { "Content-Type": "application/json" },
        });
      }

      const headers = new Headers(init.headers || (input instanceof Request ? input.headers : undefined));
      headers.set("Authorization", `Bearer ${session.access_token}`);
      const response = await nativeFetch(input, { ...init, headers });
      if (response.status === 401 && !isPublicPage()) redirectToSignIn();
      return response;
    };

    const { data, error } = await supabaseClient.auth.getSession();
    if (error) throw error;
    currentSession = data.session;
    if (window.location.pathname === signInPath && hasAuthCallback && !currentSession && !callbackError) {
      showAuthError("Google returned to Patch, but no sign-in session was created. Please try again.");
    }

    supabaseClient.auth.onAuthStateChange((_event, session) => {
      currentSession = session;
      if (session?.user && window.location.pathname === signInPath) {
        redirectAfterSignIn();
      } else if (!session && !isPublicPage()) {
        redirectToSignIn();
      }
    });

    if (currentSession?.user && window.location.pathname === signInPath) {
      redirectAfterSignIn();
    } else if (!currentSession && window.location.pathname !== signInPath && !isPublicPage()) {
      redirectToSignIn();
    }

    return { client: supabaseClient, session: currentSession, user: currentSession?.user || null, error: null };
  }

  window.patchAuthReady = initialize()
    .catch((error) => {
      showAuthError(error.message || "Supabase authentication could not be initialized.");
      return { client: null, session: null, user: null, error };
    })
    .finally(() => {
      document.documentElement.classList.remove("patch-auth-pending");
    });

  window.patchSignInWithGoogle = async () => {
    const auth = await window.patchAuthReady;
    if (auth.error || !auth.client) return { error: auth.error || new Error("Supabase is unavailable.") };

    const params = new URLSearchParams(window.location.search);
    const next = safeNext(params.get("next") || sessionStorage.getItem("patch_auth_next"));
    sessionStorage.setItem("patch_auth_next", next);
    const redirectUrl = new URL(signInPath, window.location.origin);
    redirectUrl.searchParams.set("next", next);
    const redirectTo = redirectUrl.toString();
    const result = await auth.client.auth.signInWithOAuth({
      provider: "google",
      options: {
        redirectTo,
        queryParams: { prompt: "select_account" },
        skipBrowserRedirect: true,
      },
    });
    if (result.error) return result;
    if (!result.data?.url) {
      return { error: new Error("Supabase returned no Google sign-in URL. Enable the Google provider in Supabase > Authentication > Providers.") };
    }
    window.location.assign(result.data.url);
    return result;
  };

  window.patchSignOut = async () => {
    const auth = await window.patchAuthReady;
    if (auth.error || !auth.client) throw auth.error || new Error("Supabase is unavailable.");
    const { error } = await auth.client.auth.signOut();
    if (error) throw error;
    window.location.replace(signInPath);
  };
})();
