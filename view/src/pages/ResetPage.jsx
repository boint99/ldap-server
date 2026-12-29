import { useEffect, useRef, useState, useCallback } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../utils/api";
import {
  validatePw,
  strength,
  STRENGTH_LABEL,
  STRENGTH_CLASS,
  generatePassword,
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
const KeyIcon = () => (
  <svg
    viewBox="0 0 24 24"
    strokeWidth="2"
    strokeLinecap="round"
    strokeLinejoin="round"
  >
    <path d="M21 2l-2 2m-7.61 7.61a5.5 5.5 0 1 1-7.778 7.778 5.5 5.5 0 0 1 7.777-7.777zm0 0L15.5 7.5m0 0l3 3L22 7l-3-3m-3.5 3.5L19 4" />
  </svg>
);
const MailKeyIcon = () => (
  <svg
    viewBox="0 0 24 24"
    strokeWidth="2"
    strokeLinecap="round"
    strokeLinejoin="round"
  >
    <path d="M4 4h16a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z" />
    <path d="M22 6l-10 7L2 6" />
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
        const cls =
          n < step ? "step done" : n === step ? "step active" : "step";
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
      <button
        type="button"
        className="pw-rule-btn"
        tabIndex={0}
        aria-label="Quy tắc mật khẩu"
      >
        ?
      </button>
      <div className="pw-rule-popup" role="tooltip">
        <div className="pw-rule-header">Quy tắc đặt mật khẩu:</div>
        <ul className="pw-rule-list">
          <li>
            Phải chứa chữ <strong>HOA</strong>, chữ thường, <strong>số</strong>{" "}
            và ký tự đặc biệt:
            <br />
            <code>~!@#$%^&amp;*()_+`-={}[]:;"'&lt;&gt;?/</code>
          </li>
          <li>
            Độ dài tối thiểu là <strong>8</strong>
          </li>
          <li>
            Không chứa tên tài khoản và các mẫu dễ đoán:{" "}
            <code>123, 456, 789, abc, 369, 741, 852</code>…
          </li>
          <li>
            Không chứa cụm phổ biến:{" "}
            <code>
              qwerty, password, passw0rd, abc123, iloveyou, 123123, 696969
            </code>
            …
          </li>
          <li>
            Không chứa thông tin cá nhân: tên đăng nhập, email, họ &amp; tên
          </li>
          <li>
            Không chứa dãy <strong>5+ ký tự</strong> liên tiếp:{" "}
            <code>12345, 54321, 67890, abcde</code>…
          </li>
          <li>
            Ví dụ đúng: <code>1Qaz@123</code>
          </li>
        </ul>
      </div>
    </span>
  );
}

// Cặp field "mật khẩu mới" + "xác nhận" + thanh độ mạnh — dùng chung cho mọi luồng
function NewPwFields({
  newPw,
  onNewPwChange,
  confirmPw,
  setConfirmPw,
  showNew,
  setShowNew,
  showConfirm,
  setShowConfirm,
  disabled = false,
  username = "",
}) {
  const lv = strength(newPw);
  const matchText = confirmPw
    ? newPw === confirmPw
      ? "Mật khẩu khớp"
      : "Mật khẩu chưa khớp"
    : "";

  const handleSuggest = () => {
    const pw = generatePassword(username);
    onNewPwChange(pw);
    setConfirmPw(pw);
    setShowNew(true);
    setShowConfirm(true);
  };
  return (
    <>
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
            disabled={disabled}
          />
          <button
            type="button"
            className="toggle-pw"
            onClick={() => setShowNew((s) => !s)}
          >
            <EyeIcon />
          </button>
        </div>
        <div className="sb-wrap">
          <div className="sb">
            <div className={"sf " + STRENGTH_CLASS[lv]} />
          </div>
          <div className="sl">{newPw ? STRENGTH_LABEL[lv] : ""}</div>
        </div>
        <div className="suggest-row">
          <button
            type="button"
            className="suggest-link"
            onClick={handleSuggest}
            disabled={disabled}
          >
            Gợi ý mật khẩu mạnh
          </button>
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
            disabled={disabled}
          />
          <button
            type="button"
            className="toggle-pw"
            onClick={() => setShowConfirm((s) => !s)}
          >
            <EyeIcon />
          </button>
        </div>
        <div
          className={
            "mh " + (confirmPw ? (newPw === confirmPw ? "mok" : "merr") : "")
          }
        >
          {matchText}
        </div>
      </div>
    </>
  );
}

export default function ResetPage({ view = "home" }) {
  // view: "home" (màn chọn) | "forgot" (OTP/email) | "change" (biết MK cũ) | "token" (link email)
  const navigate = useNavigate();
  const tokenMode = view === "token";
  const [step, setStep] = useState(1);
  const [token, setToken] = useState("");
  // Trạng thái kiểm tra link token: checking | valid | invalid
  const [tokenState, setTokenState] = useState("checking");

  useEffect(() => {
    document.title = "Trung Tâm Hỗ Trợ CNTT";
  }, []);

  const [username, setUsername] = useState("");
  const [userInfo, setUserInfo] = useState(null); // {display_name, mail}
  const [canSend, setCanSend] = useState(false);
  const [otp, setOtp] = useState("");

  const [oldPw, setOldPw] = useState("");
  const [showOld, setShowOld] = useState(false);
  const [newPw, setNewPw] = useState("");
  const [confirmPw, setConfirmPw] = useState("");
  const [showNew, setShowNew] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);

  const [otpSentMsg, setOtpSentMsg] = useState("");
  const [countdown, setCountdown] = useState(0);
  const [resendLeft, setResendLeft] = useState(0);

  const [alerts, setAlerts] = useState({});
  const [loading, setLoading] = useState({
    send: false,
    verify: false,
    reset: false,
    forgot: false,
    change: false,
  });

  const lookupTimer = useRef(null);
  const cdTimer = useRef(null);
  const resendTimer = useRef(null);

  const setAlert = (id, type, msg) =>
    setAlerts((a) => ({ ...a, [id]: msg ? { type, msg } : null }));

  // ── token view: đọc ?token= từ link email ────────────────────────────────
  useEffect(() => {
    if (view !== "token") return;
    const t = new URLSearchParams(window.location.search).get("token");
    if (!t) {
      setToken("");
      setStep(3);
      setTokenState("invalid");
      setAlert(3, "err", "Link không hợp lệ hoặc đã hết hạn");
      return;
    }
    setTokenState("checking");
    (async () => {
      const { data } = await api.get(
        `/api/verify-reset-token?token=${encodeURIComponent(t)}`,
      );
      if (data.valid) {
        setToken(t);
        setUsername(data.username);
        setUserInfo({ display_name: data.display_name, mail: "" });
        setStep(3);
        setTokenState("valid");
      } else {
        setToken("");
        setStep(3);
        setTokenState("invalid");
        setAlert(3, "err", data.message || "Link không hợp lệ hoặc đã hết hạn");
      }
    })();
  }, [view]);

  // ── an toàn: link cũ dạng /?token= → chuyển sang route đặt lại ────────────
  useEffect(() => {
    if (view !== "home") return;
    const t = new URLSearchParams(window.location.search).get("token");
    if (t)
      navigate(`/dat-lai-mat-khau?token=${encodeURIComponent(t)}`, {
        replace: true,
      });
  }, [view, navigate]);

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

  useEffect(
    () => () => {
      clearInterval(cdTimer.current);
      clearInterval(resendTimer.current);
      clearTimeout(lookupTimer.current);
    },
    [],
  );

  // ── quay về màn chọn (đổi route → component remount, state tự reset) ──────
  // opts.replace = true → thay thế entry lịch sử (Back KHÔNG quay lại trang này).
  // Dùng cho link token hỏng/hết hạn để user không back về được link vô hiệu.
  const goChoose = (opts) => {
    clearInterval(cdTimer.current);
    clearInterval(resendTimer.current);
    clearTimeout(lookupTimer.current);
    navigate("/", { replace: opts?.replace === true });
  };

  // ── lookup user (debounce) ───────────────────────────────────────────────
  const onUsernameChange = (val) => {
    setUsername(val);
    setUserInfo(null);
    setCanSend(false);
    setAlert(1, null);
    setAlert("c", null);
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
      // Contract: { success, source, message, data: { domain_user? } }
      // success=false (không tìm thấy / lỗi) → data rỗng → báo "không tồn tại".
      const du = (data?.success && data?.data?.domain_user) || {};
      if (du.exists && du.email) {
        setUserInfo({ display_name: du.display_name, mail: du.email });
        setCanSend(true);
      } else if (du.exists && !du.email) {
        setUserInfo({ display_name: du.display_name, mail: "" });
        if (view === "forgot")
          setAlert(
            1,
            "err",
            "Tài khoản chưa có thông tin trên hệ thống, vui lòng liên hệ quản trị viên",
          );
      } else {
        setAlert(
          view === "change" ? "c" : 1,
          "err",
          `Tên đăng nhập "${un}" không tồn tại`,
        );
      }
    } catch (_) {
      /* ignore */
    }
  };

  // ── send OTP ─────────────────────────────────────────────────────────────
  const doSendOtp = async (un) =>
    (await api.post("/api/send-otp", { username: un })).data;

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

  // ── forgot password: gửi link qua email (11a) ────────────────────────────
  const onForgot = async () => {
    const un = username.trim();
    if (!un) return setAlert(1, "err", "Vui lòng nhập tên đăng nhập trước");
    setLoading((l) => ({ ...l, forgot: true }));
    try {
      const { data } = await api.post("/api/request-reset-link", {
        username: un,
      });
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
    if (otp.length !== 6)
      return setAlert(2, "err", "Vui lòng nhập đủ 6 chữ số");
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
    if (newPw !== confirmPw)
      return setAlert(3, "err", "Mật khẩu xác nhận không khớp");
    const err = validatePw(newPw, username);
    if (err) return setAlert(3, "err", err);

    setLoading((l) => ({ ...l, reset: true }));
    try {
      const { data } = tokenMode
        ? await api.post("/api/reset-with-token", {
            token,
            new_password: newPw,
          })
        : await api.post("/api/reset-password", {
            username,
            otp,
            new_password: newPw,
          });
      if (data.success) {
        setAlert(3, "ok", data.message);
        if (!tokenMode) setTimeout(goChoose, 3000);
      } else {
        setAlert(3, "err", data.message || "Reset thất bại");
        if (!tokenMode && data.message && data.message.includes("OTP"))
          setStep(2);
      }
    } catch (_) {
      setAlert(3, "err", "Không kết nối được backend");
    } finally {
      setLoading((l) => ({ ...l, reset: false }));
    }
  };

  // ── đổi mật khẩu (biết mật khẩu cũ) ──────────────────────────────────────
  const onChangePassword = async () => {
    setAlert("c", null);
    const un = username.trim();
    if (!un) return setAlert("c", "err", "Vui lòng nhập tên đăng nhập");
    if (!oldPw) return setAlert("c", "err", "Vui lòng nhập mật khẩu hiện tại");
    if (!newPw) return setAlert("c", "err", "Vui lòng nhập mật khẩu mới");
    if (newPw !== confirmPw)
      return setAlert("c", "err", "Mật khẩu xác nhận không khớp");
    if (newPw === oldPw)
      return setAlert("c", "err", "Mật khẩu mới phải khác mật khẩu hiện tại");
    const err = validatePw(newPw, un);
    if (err) return setAlert("c", "err", err);

    setLoading((l) => ({ ...l, change: true }));
    try {
      const { data } = await api.post("/api/change-password", {
        username: un,
        old_password: oldPw,
        new_password: newPw,
      });
      if (data.success) {
        setAlert("c", "ok", data.message);
        setOldPw("");
        setNewPw("");
        setConfirmPw("");
        setTimeout(goChoose, 3000);
      } else {
        setAlert("c", "err", data.message || "Đổi mật khẩu thất bại");
      }
    } catch (_) {
      setAlert("c", "err", "Không kết nối được backend");
    } finally {
      setLoading((l) => ({ ...l, change: false }));
    }
  };

  const onNewPwChange = (val) => {
    setNewPw(val);
    const alertId = view === "change" ? "c" : 3;
    if (val.length >= 8) {
      const err = validatePw(val, username);
      if (err) setAlert(alertId, "err", err);
      else setAlert(alertId, null);
    } else {
      setAlert(alertId, null);
    }
  };

  const cdStr = `${Math.floor(countdown / 60)}:${(countdown % 60).toString().padStart(2, "0")}`;

  const TITLES = {
    home: "Trung Tâm Hỗ Trợ CNTT",
    change: "Đổi Mật Khẩu máy tính",
    forgot: "Quên Mật Khẩu máy tính",
    token: "Đặt Lại Mật Khẩu",
  };
  const pageTitle = TITLES[view] || TITLES.home;

  const UserChip = () =>
    userInfo ? (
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
    ) : null;

  return (
    <div className="public-page">
      <div className="card">
        <div className="hdr">
          <img src="/images/logo-black.png" alt="ACT Logo" className="logo" />
          <div>
            <h1>{pageTitle}</h1>
          </div>
        </div>

        {/* ══ Màn hình chọn (mặc định) ══ */}
        {view === "home" && (
          <div>
            <div className="mode-cards">
              <button
                type="button"
                className="mode-card"
                onClick={() => navigate("/doi-mat-khau")}
              >
                <span className="mc-ico">
                  <KeyIcon />
                </span>
                <span>
                  <span className="mc-title">Đổi mật khẩu máy tính</span>
                  <span className="mc-desc">
                    Bạn còn nhớ mật khẩu hiện tại và muốn đổi mật khẩu mới
                  </span>
                </span>
              </button>
              <button
                type="button"
                className="mode-card"
                onClick={() => navigate("/quen-mat-khau")}
              >
                <span className="mc-ico">
                  <MailKeyIcon />
                </span>
                <span>
                  <span className="mc-title">Quên mật khẩu máy tính</span>
                  <span className="mc-desc">
                    Xác thực qua OTP hoặc nhận link đặt lại qua email
                  </span>
                </span>
              </button>
            </div>
            <div className="footer">Hệ thống quản lý nội bộ</div>
          </div>
        )}

        {/* ══ Luồng QUÊN MẬT KHẨU (OTP / email) ══ */}
        {view === "forgot" && (
          <div>
            <StepIndicator step={step} />

            {step === 1 && (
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
                  <p className="field-hint">
                    Tên đăng nhập là phần trước dấu <b>@</b> trong email cá nhân
                    (không gồm <b>@...</b>).
                  </p>
                  <UserChip />
                </div>

                <button
                  className="btn"
                  onClick={onSendOtp}
                  disabled={!canSend || loading.send}
                >
                  {loading.send && <div className="spin" />}
                  <span>{loading.send ? "Đang xử lý..." : "Gửi mã OTP"}</span>
                </button>

                <div className="forgot-link">
                  <button onClick={onForgot} disabled={loading.forgot}>
                    {loading.forgot
                      ? "Đang gửi..."
                      : "Gửi link đặt lại qua email"}
                  </button>
                </div>

                <Alert alert={alerts[1]} />
              </div>
            )}

            {step === 2 && (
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
                    <span
                      className={
                        "countdown" + (countdown <= 60 ? " urgent" : "")
                      }
                    >
                      {countdown <= 0 ? "Hết hạn" : cdStr}
                    </span>
                  </span>
                  <button
                    className="resend-btn"
                    onClick={onResend}
                    disabled={resendLeft > 0}
                  >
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
                    onChange={(e) =>
                      setOtp(e.target.value.replace(/\D/g, "").slice(0, 6))
                    }
                  />
                </div>
                <button
                  className="btn"
                  onClick={onVerifyOtp}
                  disabled={countdown <= 0 || loading.verify}
                >
                  {loading.verify && <div className="spin" />}
                  <span>
                    {loading.verify ? "Đang xử lý..." : "Xác nhận OTP"}
                  </span>
                </button>
                <Alert alert={alerts[2]} />
              </div>
            )}

            {step === 3 && (
              <div>
                <NewPwFields
                  newPw={newPw}
                  onNewPwChange={onNewPwChange}
                  confirmPw={confirmPw}
                  setConfirmPw={setConfirmPw}
                  showNew={showNew}
                  setShowNew={setShowNew}
                  showConfirm={showConfirm}
                  setShowConfirm={setShowConfirm}
                  username={username}
                />
                <button
                  className="btn"
                  onClick={onReset}
                  disabled={loading.reset}
                >
                  {loading.reset && <div className="spin" />}
                  <span>
                    {loading.reset ? "Đang xử lý..." : "Đặt lại mật khẩu"}
                  </span>
                </button>
                <Alert alert={alerts[3]} />
              </div>
            )}

            <div className="back-link">
              <button onClick={goChoose}>← Quay lại</button>
            </div>
          </div>
        )}

        {/* ══ Luồng ĐỔI MẬT KHẨU (biết MK cũ) ══ */}
        {view === "change" && (
          <div>
            <div className="fg">
              <label htmlFor="cuser">Tên đăng nhập</label>
              <div className="iw">
                <input
                  type="text"
                  id="cuser"
                  placeholder="vd: nguyen.van.a"
                  autoComplete="username"
                  spellCheck="false"
                  value={username}
                  onChange={(e) => onUsernameChange(e.target.value)}
                />
              </div>
              <p className="field-hint">
                Tên đăng nhập là phần trước dấu <b>@</b> trong email cá nhân
                (không gồm <b>@...</b>).
              </p>
              <UserChip />
            </div>

            <div className="fg">
              <label htmlFor="oldPw">Mật khẩu hiện tại</label>
              <div className="iw">
                <input
                  type={showOld ? "text" : "password"}
                  id="oldPw"
                  placeholder="Nhập mật khẩu hiện tại"
                  autoComplete="current-password"
                  value={oldPw}
                  onChange={(e) => {
                    setOldPw(e.target.value);
                    setAlert("c", null);
                  }}
                />
                <button
                  type="button"
                  className="toggle-pw"
                  onClick={() => setShowOld((s) => !s)}
                >
                  <EyeIcon />
                </button>
              </div>
            </div>

            <NewPwFields
              newPw={newPw}
              onNewPwChange={onNewPwChange}
              confirmPw={confirmPw}
              setConfirmPw={setConfirmPw}
              showNew={showNew}
              setShowNew={setShowNew}
              showConfirm={showConfirm}
              setShowConfirm={setShowConfirm}
              username={username}
            />

            <button
              className="btn"
              onClick={onChangePassword}
              disabled={loading.change}
            >
              {loading.change && <div className="spin" />}
              <span>{loading.change ? "Đang xử lý..." : "Đổi mật khẩu"}</span>
            </button>
            <Alert alert={alerts["c"]} />

            <div className="back-link">
              <button onClick={goChoose}>← Quay lại</button>
            </div>
          </div>
        )}

        {/* ══ Token mode: đang kiểm tra link ══ */}
        {tokenMode && tokenState === "checking" && (
          <div className="token-checking">
            <div className="spin" />
            <span>Đang kiểm tra link...</span>
          </div>
        )}

        {/* ══ Token mode: link hỏng/hết hạn → cho về trang chính ══ */}
        {tokenMode && tokenState === "invalid" && (
          <div className="token-invalid">
            <Alert
              alert={
                alerts[3] || {
                  type: "err",
                  msg: "Link không hợp lệ hoặc đã hết hạn",
                }
              }
            />
            <p className="token-invalid-hint">Vui lòng quay về trang chính.</p>
            <button className="btn" onClick={() => goChoose({ replace: true })}>
              <span>Về trang chính</span>
            </button>
          </div>
        )}

        {/* ══ Token mode: đặt mật khẩu mới qua link ══ */}
        {tokenMode && tokenState === "valid" && (
          <div>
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
            <NewPwFields
              newPw={newPw}
              onNewPwChange={onNewPwChange}
              confirmPw={confirmPw}
              setConfirmPw={setConfirmPw}
              showNew={showNew}
              setShowNew={setShowNew}
              showConfirm={showConfirm}
              setShowConfirm={setShowConfirm}
              disabled={!token}
              username={username}
            />
            <button
              className="btn"
              onClick={onReset}
              disabled={loading.reset || !token}
            >
              {loading.reset && <div className="spin" />}
              <span>
                {loading.reset ? "Đang xử lý..." : "Đặt lại mật khẩu"}
              </span>
            </button>
            <Alert alert={alerts[3]} />
          </div>
        )}

        {view !== "home" && (
          <div className="footer">Hệ thống quản lý nội bộ</div>
        )}
      </div>
    </div>
  );
}
