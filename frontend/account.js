const $ = id => document.getElementById(id);
let config;
const tokenKey = "pdbi-access";
const flowKey = "pdbi-login";
const callback = () => location.origin + "/";
const base64url = bytes => btoa(String.fromCharCode(...bytes)).replaceAll("+", "-").replaceAll("/", "_").replaceAll("=", "");
function random() { return base64url(crypto.getRandomValues(new Uint8Array(32))); }

export async function api(path, method = "GET", data, headers = {}) {
  const token = sessionStorage.getItem(tokenKey);
  const response = await fetch(path, {method, headers: {"Content-Type": "application/json", ...headers,
    ...(token ? {Authorization: "Bearer " + token} : {})}, body: data === undefined ? undefined : JSON.stringify(data)});
  const body = await response.json();
  if (response.status === 401) {
    sessionStorage.removeItem(tokenKey);
    signedIn(false);
    throw Error("Sign in to continue.");
  }
  if (response.status === 429) {
    const seconds = Number(response.headers.get("Retry-After") || body.retry_after);
    throw Error("Rate limit reached. Try again in " + seconds + " seconds.");
  }
  if (!response.ok) throw Error(Object.values(body.fields || {}).join(". ") || body.error || "Request failed");
  return body;
}

function signedIn(value) {
  $("workspace").hidden = !value;
  $("signin").hidden = value;
  $("signout").hidden = !value;
  $("delete-account").hidden = !value;
  if (!value) $("identity").textContent = "";
}

async function authorize(signup) {
  const verifier = random(), state = random();
  const hash = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier));
  sessionStorage.setItem(flowKey, JSON.stringify({verifier, state}));
  const params = new URLSearchParams({response_type:"code", client_id:config.client_id, redirect_uri:callback(),
    scope:"openid pdbi/read pdbi/write", state, code_challenge:base64url(new Uint8Array(hash)), code_challenge_method:"S256"});
  location.assign(config.domain + (signup ? "/signup?" : "/oauth2/authorize?") + params);
}

async function finishLogin() {
  const params = new URLSearchParams(location.search);
  if (!params.has("code") && !params.has("error")) return;
  const flow = JSON.parse(sessionStorage.getItem(flowKey) || "null");
  sessionStorage.removeItem(flowKey);
  history.replaceState(null, "", "/");
  if (!flow || flow.state !== params.get("state")) throw Error("Sign-in session expired. Try again.");
  if (params.has("error")) throw Error("Sign-in was canceled or declined.");
  const response = await fetch(config.domain + "/oauth2/token", {method:"POST",
    body:new URLSearchParams({grant_type:"authorization_code", client_id:config.client_id,
      redirect_uri:callback(), code:params.get("code"), code_verifier:flow.verifier})});
  if (!response.ok) throw Error("Sign-in expired. Try again.");
  const tokens = await response.json();
  sessionStorage.setItem(tokenKey, tokens.access_token);
}

export async function initializeAccount() {
  config = await api("/session-config");
  const local = config.mode === "local";
  $("local-accounts").hidden = !local;
  $("cognito-accounts").hidden = local;
  $("fixture-note").hidden = !local;
  $("signin").hidden = false;
  for (const button of document.querySelectorAll("[data-local-user]")) {
    button.onclick = async () => {
      try { await api("/local/session", "POST", {user:button.dataset.localUser}); location.replace("/"); }
      catch (err) { $("login-msg").textContent = err.message; }
    };
  }
  $("login").onclick = () => authorize(false).catch(err => $("login-msg").textContent = err.message);
  $("register").hidden = Boolean(config.invite_only);
  $("register").onclick = () => authorize(true).catch(err => $("login-msg").textContent = err.message);
  const signOut = async () => {
    if (local) await api("/local/session", "POST", {user:""});
    sessionStorage.removeItem(tokenKey);
    sessionStorage.removeItem(flowKey);
    location.replace(local ? "/" : config.domain + "/logout?" + new URLSearchParams({
      client_id:config.client_id, logout_uri:callback()}));
  };
  $("signout").onclick = signOut;
  $("delete-account").onclick = async () => {
    if (!confirm("Delete your pdbi account? This removes your sign-in, query history and email notifications. It cannot be undone.")) return;
    try {
      await api("/api/account", "DELETE");
    } catch (err) {
      alert("Account deletion failed: " + err.message);
      return;
    }
    await signOut();
  };
  if (!local) {
    await finishLogin();
    if (!sessionStorage.getItem(tokenKey)) return false;
  }
  try {
    const account = await api("/api/account");
    signedIn(true);
    $("identity").textContent = (local ? "Local · " : "") + (account.username || account.subject);
    return true;
  } catch (err) {
    if (err.message !== "Sign in to continue.") throw err;
    return false;
  }
}
