import { useEffect, useRef, useState, useCallback } from "react";
import { api } from "../utils/api";
import {
  validatePw,
  strength,
  STRENGTH_LABEL,
  STRENGTH_CLASS,
} from "../utils/validators";
import "../styles/public.css";

const IcoOk = () => (
  <svg viewBox="0 0 20 20">
    <path
      fillRule="evenodd"
      d="M10 18a8 8 0 1 0 0-16 8 8 0 0 0 0 16zm3.707-9.293a1 1 0 0 0-1.414-1.414L9 10.586 7.707 9.293a1 1 0 0 0-1.414 1.414l2 2a1 1 0 0 0 1.414 0l4-4z"
      clipRule="evenodd"
    />
  </svg>
);
const IcoErr = () => (
  <svg viewBox="0 0 20 20">
    <path
      fillRule="evenodd"
      d="M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0zm-7 4a1 1 0 1 1-2 0 1 1 0 0 1 2 0zm-1-9a1 1 0 0 0-1 1v4a1 1 0 1 0 2 0V6a1 1 0 0 0-1-1z"
      clipRule="evenodd"
    />
  </svg>
);
const EyeIcon = () => (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
    <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z" />
    <circle cx="12" cy="12" r="3" />
  </svg>
);

function Alert({ alert }) {
  if (!alert) return null;
  return (
    <div className={"alert " + (alert.type === "ok" ? "ok" : "err")}>
      {alert.type === "ok" ? <IcoOk /> : <IcoErr />}
      <span>{alert.msg}</span>
    </div>
  );
}

function StepIndicator({ step }) {
  const labels = ["Tài khoản", "Xác thực OTP", "Mật khẩu mới"];
  return (
    <div className="steps">
      {labels.map((label, i) => {
        const n = i + 1;
        const cls = n < step ? "step done" : n === step ? "step active" : "step";
        return (
          <div className={cls} key={n}>
            <div className="step-num">
              {n < step ? (
                <svg width="14" height="14" fill="white" viewBox="0 0 20 20">
                  <path
                    fillRule="evenodd"
                    d="M16.707 5.293a1 1 0 0 1 0 1.414l-8 8a1 1 0 0 1-1.414 0l-4-4a1 1 0 0 1 1.414-1.414L8 12.586l7.293-7.293a1 1 0 0 1 1.414 0z"
                    clipRule="evenodd"
                  />
                </svg>
              ) : (
                n
              )}
            </div>
            <div className="step-label">{label}</div>
          </div>
        );
      })}
    </div>
  );
}

function PwRuleTooltip() {
  return (
    <span className="pw-rule-wrap">
      <button type="button" className="pw-rule-btn" tabIndex={0} aria-label="Quy tắc mật khẩu">
        ?
      </button>
      <div className="pw-rule-popup" role="tooltip">
        <div className="pw-rule-header">Quy tắc đặt mật khẩu:</div>
        <ul className="pw-rule-list">
          <li>
            Phải chứa chữ <strong>HOA</strong>, chữ thường, <strong>số</strong> và ký tự đặc biệt:
            <br />
            <code>~!@#$%^&amp;*()_+`-={}[]:;"'&lt;&gt;?/</code>
          </li>
          <li>Độ dài tối thiểu là <strong>8</strong></li>
          <li>
            Không chứa tên tài khoản và các mẫu dễ đoán:{" "}
            <code>123, 456, 789, abc, 369, 741, 852</code>…
          </li>
          <li>
            Không chứa cụm phổ biến:{" "}
            <code>qwerty, password, passw0rd, abc123, iloveyou, 123123, 696969</code>…
          </li>
          <li>Không chứa thông tin cá nhân: tên đăng nhập, email, họ &amp; tên</li>
          <li>
            Không chứa dãy <strong>5+ ký tự</strong> liên tiếp:{" "}
            <code>12345, 54321, 67890, abcde</code>…
          </li>
          <li>Ví dụ đúng: <code>1Qaz@123</code></li>
        </ul>
      </div>
    </span>
  );
}

export default function ResetPage() {
  const [step, setStep] = useState(1);
  const [tokenMode, setTokenMode] = useState(false);
  const [token, setToken] = useState("");

  const [username, setUsername] = useState("");
  const [userInfo, setUserInfo] = useState(null); // {display_name, mail}
  const [canSend, setCanSend] = useState(false);
  const [otp, setOtp] = useState("");

  const [newPw, setNewPw] = useState("");
  const [confirmPw, setConfirmPw] = useState("");
  const [showNew, setShowNew] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);

  const [otpSentMsg, setOtpSentMsg] = useState("");
  const [countdown, setCountdown] = useState(0);
  const [resendLeft, setResendLeft] = useState(0);

  const [alerts, setAlerts] = useState({ 1: null, 2: null, 3: null });
  const [loading, setLoading] = useState({ send: false, verify: false, reset: false, forgot: false });

  const lookupTimer = useRef(null);
  const cdTimer = useRef(null);
  const resendTimer = useRef(null);

  const setAlert = (id, type, msg) =>
    setAlerts((a) => ({ ...a, [id]: msg ? { type, msg } : null }));

  // ── token mode: đọc ?token= khi load ────────────────────────────────────
  useEffect(() => {
    const t = new URLSearchParams(window.location.search).get("token");
    if (!t) return;
    (async () => {
      const { data } = await api.get(
        `/api/verify-reset-token?token=${encodeURIComponent(t)}`,
      );
      if (data.valid) {
        setTokenMode(true);
        setToken(t);
        setUsername(data.username);
        setUserInfo({ display_name: data.display_name, mail: "" });
        setStep(3);
      } else {
        setTokenMode(true);
        setToken("");
        setStep(3);
        setAlert(3, "err", data.message || "Link không hợp lệ hoặc đã hết hạn");
      }
    })();
  }, []);

  // ── countdown OTP ────────────────────────────────────────────────────────
  const startCountdown = useCallback((sec) => {
    clearInterval(cdTimer.current);
    setCountdown(sec);
    cdTimer.current = setInterval(() => {
      setCountdown((r) => {
        if (r <= 1) {
          clearInterval(cdTimer.current);
          setAlert(2, "err", "Mã OTP đã hết hạn — vui lòng gửi lại");
          return 0;
        }
        return r - 1;
      });
    }, 1000);
  }, []);

  const startResend = useCallback((sec) => {
    clearInterval(resendTimer.current);
    setResendLeft(sec);
    resendTimer.current = setInterval(() => {
      setResendLeft((r) => {
        if (r <= 1) {
          clearInterval(resendTimer.current);
          return 0;
        }
        return r - 1;
      });
    }, 1000);
  }, []);

  useEffect(() => () => {
    clearInterval(cdTimer.current);
    clearInterval(resendTimer.current);
    clearTimeout(lookupTimer.current);
  }, []);

  // ── lookup user (debounce) ───────────────────────────────────────────────
  const onUsernameChange = (val) => {
    setUsername(val);
    setUserInfo(null);
    setCanSend(false);
    setAlert(1, null);
    clearTimeout(lookupTimer.current);
    if (!val.trim()) return;
    lookupTimer.current = setTimeout(() => lookupUser(val.trim()), 600);
  };

  const lookupUser = async (un) => {
    setCanSend(false);
    try {
      const { data } = await api.get(
        `/api/check-user?username=${encodeURIComponent(un)}`,
      );
      if (data.exists && data.has_email) {
        setUserInfo({ display_name: data.display_name, mail: data.mail });
        setCanSend(true);
      } else if (data.exists && !data.has_email) {
        setUserInfo({ display_name: data.display_name, mail: "" });
        setAlert(1, "err", "Tài khoản chưa có thông tin trên hệ thống, vui lòng liên hệ quản trị viên");
      } else {
        setAlert(1, "err", `Tên đăng nhập "${un}" không tồn tại`);
      }
    } catch (_) {
      /* ignore */
    }
  };

  // ── send OTP ─────────────────────────────────────────────────────────────
  const doSendOtp = async (un) => (await api.post("/api/send-otp", { username: un })).data;

  const onSendOtp = async () => {
    setAlert(1, null);
    const un = username.trim();
    if (!un) return setAlert(1, "err", "Vui lòng nhập tên đăng nhập");
    setLoading((l) => ({ ...l, send: true }));
    try {
      const d = await doSendOtp(un);
      if (d.success) {
        setOtpSentMsg(d.message);
        setOtp("");
        setAlert(2, null);
        setStep(2);
        startCountdown(d.expires_in || 300);
        startResend(60);
      } else {
        setAlert(1, "err", d.message || "Không thể gửi OTP");
      }
    } catch (_) {
      setAlert(1, "err", "Không kết nối được backend");
    } finally {
      setLoading((l) => ({ ...l, send: false }));
    }
  };

  const onResend = async () => {
    setAlert(2, null);
    if (!username) return;
    try {
      const d = await doSendOtp(username);
      if (d.success) {
        setOtpSentMsg(d.message);
        setOtp("");
        startCountdown(d.expires_in || 300);
        startResend(60);
      } else setAlert(2, "err", d.message);
    } catch (_) {
      setAlert(2, "err", "Không kết nối được backend");
    }
  };

  // ── forgot password (11a) ────────────────────────────────────────────────
  const onForgot = async () => {
    const un = username.trim();
    if (!un) return setAlert(1, "err", "Vui lòng nhập tên đăng nhập trước");
    setLoading((l) => ({ ...l, forgot: true }));
    try {
      const { data } = await api.post("/api/request-reset-link", { username: un });
      setAlert(1, data.success ? "ok" : "err", data.message || "");
    } catch (_) {
      setAlert(1, "err", "Không kết nối được backend");
    } finally {
      setLoading((l) => ({ ...l, forgot: false }));
    }
  };

  // ── verify OTP ───────────────────────────────────────────────────────────
  const onVerifyOtp = async () => {
    setAlert(2, null);
    if (otp.length !== 6) return setAlert(2, "err", "Vui lòng nhập đủ 6 chữ số");
    setLoading((l) => ({ ...l, verify: true }));
    try {
      const { data } = await api.post("/api/verify-otp", { username, otp });
      if (!data.success) {
        setAlert(2, "err", data.message || "Mã OTP không đúng");
        return;
      }
      clearInterval(cdTimer.current);
      setAlert(3, null);
      setNewPw("");
      setConfirmPw("");
      setStep(3);
    } catch (_) {
      setAlert(2, "err", "Không kết nối được backend");
    } finally {
      setLoading((l) => ({ ...l, verify: false }));
    }
  };

  // ── reset password (OTP flow hoặc token flow) ────────────────────────────
  const onReset = async () => {
    setAlert(3, null);
    if (!newPw) return setAlert(3, "err", "Vui lòng nhập mật khẩu mới");
    if (newPw !== confirmPw) return setAlert(3, "err", "Mật khẩu xác nhận không khớp");
    const err = validatePw(newPw, username);
    if (err) return setAlert(3, "err", err);

    setLoading((l) => ({ ...l, reset: true }));
    try {
      const { data } = tokenMode
        ? await api.post("/api/reset-with-token", { token, new_password: newPw })
        : await api.post("/api/reset-password", { username, otp, new_password: newPw });
      if (data.success) {
        setAlert(3, "ok", data.message);
        if (!tokenMode) {
          setTimeout(() => {
            setUsername("");
            setUserInfo(null);
            setCanSend(false);
            setOtp("");
            setNewPw("");
            setConfirmPw("");
            setAlerts({ 1: null, 2: null, 3: null });
            setStep(1);
          }, 3000);
        }
      } else {
        setAlert(3, "err", data.message || "Reset thất bại");
        if (!tokenMode && data.message && data.message.includes("OTP")) setStep(2);
      }
    } catch (_) {
      setAlert(3, "err", "Không kết nối được backend");
    } finally {
      setLoading((l) => ({ ...l, reset: false }));
    }
  };

  const onNewPwChange = (val) => {
    setNewPw(val);
    if (val.length >= 8) {
      const err = validatePw(val, username);
      setAlert(3, err ? "err" : "ok", err || "");
      if (!err) setAlert(3, null);
    } else {
      setAlert(3, null);
    }
  };

  const lv = strength(newPw);
  const matchText = confirmPw ? (newPw === confirmPw ? "Mật khẩu khớp" : "Mật khẩu chưa khớp") : "";
  const cdStr = `${Math.floor(countdown / 60)}:${(countdown % 60).toString().padStart(2, "0")}`;

  return (
    <div className="public-page">
      <div className="card">
        <div className="hdr">
          <img src="/images/logo.png" alt="ACT Logo" className="logo" />
          <div>
            <h1>Reset Mật Khẩu</h1>
            <p>Active Directory</p>
          </div>
        </div>

        {!tokenMode && <StepIndicator step={step} />}

        {/* ── Bước 1 ── */}
        {!tokenMode && step === 1 && (
          <div>
            <div className="fg">
              <label htmlFor="username">Tên đăng nhập</label>
              <div className="iw">
                <input
                  type="text"
                  id="username"
                  placeholder="vd: nguyen.van.a"
                  autoComplete="username"
                  spellCheck="false"
                  value={username}
                  onChange={(e) => onUsernameChange(e.target.value)}
                />
              </div>
              {userInfo && (
                <div className="chip on">
                  <svg viewBox="0 0 20 20">
                    <path
                      fillRule="evenodd"
                      d="M10 18a8 8 0 1 0 0-16 8 8 0 0 0 0 16zm3.707-9.293a1 1 0 0 0-1.414-1.414L9 10.586 7.707 9.293a1 1 0 0 0-1.414 1.414l2 2a1 1 0 0 0 1.414 0l4-4z"
                      clipRule="evenodd"
                    />
                  </svg>
                  <span>
                    {userInfo.display_name}
                    {userInfo.mail ? " — " + userInfo.mail : ""}
                  </span>
                </div>
              )}
            </div>

            <button className="btn" onClick={onSendOtp} disabled={!canSend || loading.send}>
              {loading.send && <div className="spin" />}
              <span>{loading.send ? "Đang xử lý..." : "Gửi mã OTP"}</span>
            </button>

            <div className="forgot-link">
              <button onClick={onForgot} disabled={loading.forgot}>
                {loading.forgot ? "Đang gửi..." : "Quên mật khẩu? Gửi link qua email"}
              </button>
            </div>

            <Alert alert={alerts[1]} />
          </div>
        )}

        {/* ── Bước 2 ── */}
        {!tokenMode && step === 2 && (
          <div>
            <div className="otp-sent-to">
              <svg viewBox="0 0 20 20">
                <path d="M2.003 5.884L10 9.882l7.997-3.998A2 2 0 0 0 16 4H4a2 2 0 0 0-1.997 1.884z" />
                <path d="M18 8.118l-8 4-8-4V14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8.118z" />
              </svg>
              <span>{otpSentMsg || "Mã OTP đã gửi đến email của bạn"}</span>
            </div>
            <div className="otp-info">
              <span>
                Mã hết hạn sau:{" "}
                <span className={"countdown" + (countdown <= 60 ? " urgent" : "")}>
                  {countdown <= 0 ? "Hết hạn" : cdStr}
                </span>
              </span>
              <button className="resend-btn" onClick={onResend} disabled={resendLeft > 0}>
                {resendLeft > 0 ? `Gửi lại (${resendLeft}s)` : "Gửi lại"}
              </button>
            </div>
            <div className="fg">
              <label htmlFor="otpInput">Nhập mã OTP (6 chữ số)</label>
              <input
                type="tel"
                id="otpInput"
                maxLength={6}
                placeholder="000000"
                autoComplete="one-time-code"
                inputMode="numeric"
                value={otp}
                onChange={(e) => setOtp(e.target.value.replace(/\D/g, "").slice(0, 6))}
              />
            </div>
            <button className="btn" onClick={onVerifyOtp} disabled={countdown <= 0 || loading.verify}>
              {loading.verify && <div className="spin" />}
              <span>{loading.verify ? "Đang xử lý..." : "Xác nhận OTP"}</span>
            </button>
            <Alert alert={alerts[2]} />
          </div>
        )}

        {/* ── Bước 3 (OTP flow hoặc token flow) ── */}
        {step === 3 && (
          <div>
            {tokenMode && (
              <div className="otp-sent-to">
                <svg viewBox="0 0 20 20">
                  <path d="M2.003 5.884L10 9.882l7.997-3.998A2 2 0 0 0 16 4H4a2 2 0 0 0-1.997 1.884z" />
                  <path d="M18 8.118l-8 4-8-4V14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8.118z" />
                </svg>
                <span>
                  Đặt mật khẩu mới
                  {userInfo?.display_name ? ` cho ${userInfo.display_name}` : ""}
                </span>
              </div>
            )}
            <div className="fg">
              <label htmlFor="newPw" className="label-with-icon">
                Mật khẩu mới
                <PwRuleTooltip />
              </label>
              <div className="iw">
                <input
                  type={showNew ? "text" : "password"}
                  id="newPw"
                  placeholder="Nhập mật khẩu mới"
                  autoComplete="new-password"
                  value={newPw}
                  onChange={(e) => onNewPwChange(e.target.value)}
                  disabled={tokenMode && !token}
                />
                <button type="button" className="toggle-pw" onClick={() => setShowNew((s) => !s)}>
                  <EyeIcon />
                </button>
              </div>
              <div className="sb-wrap">
                <div className="sb">
                  <div className={"sf " + STRENGTH_CLASS[lv]} />
                </div>
                <div className="sl">{newPw ? STRENGTH_LABEL[lv] : ""}</div>
              </div>
            </div>
            <div className="fg">
              <label htmlFor="confirmPw">Xác nhận mật khẩu</label>
              <div className="iw">
                <input
                  type={showConfirm ? "text" : "password"}
                  id="confirmPw"
                  placeholder="Nhập lại mật khẩu"
                  autoComplete="new-password"
                  value={confirmPw}
                  onChange={(e) => setConfirmPw(e.target.value)}
                  disabled={tokenMode && !token}
                />
                <button type="button" className="toggle-pw" onClick={() => setShowConfirm((s) => !s)}>
                  <EyeIcon />
                </button>
              </div>
              <div className={"mh " + (confirmPw ? (newPw === confirmPw ? "mok" : "merr") : "")}>
                {matchText}
              </div>
            </div>
            <button className="btn" onClick={onReset} disabled={loading.reset || (tokenMode && !token)}>
              {loading.reset && <div className="spin" />}
              <span>{loading.reset ? "Đang xử lý..." : "Reset Mật Khẩu"}</span>
            </button>
            <Alert alert={alerts[3]} />
          </div>
        )}

        <div className="footer">Hệ thống quản lý nội bộ</div>
      </div>
    </div>
  );
}
