// Mirror backend _validate_password (app.py) — giữ đồng bộ chính xác.
const _WEAK = [
  "1234", "12345", "123456", "1234567", "12345678", "123456789", "1234567890",
  "4321", "54321", "654321", "7654321", "87654321", "987654321", "0987654321",
  "1111", "2222", "3333", "4444", "5555", "6666", "7777", "8888", "9999",
  "0000", "111111", "000000", "aaaaaa", "password", "passw0rd",
  "abcd", "abcde", "abcdef", "qwerty", "qwertyui", "azerty",
  "iloveyou", "admin", "123123", "696969", "abc123",
];

function _hasSeq(s, minLen = 4) {
  s = s.toLowerCase();
  for (let i = 0; i <= s.length - minLen; i++) {
    const chunk = s.slice(i, i + minLen);
    const diffs = Array.from(
      { length: minLen - 1 },
      (_, j) => chunk.charCodeAt(j + 1) - chunk.charCodeAt(j),
    );
    if (diffs.every((d) => d === 1) || diffs.every((d) => d === -1)) return true;
  }
  return false;
}

export function validatePw(pw, username) {
  if (pw.length < 8) return "Mật khẩu phải có ít nhất 8 ký tự";
  const pwl = pw.toLowerCase();
  for (const w of _WEAK)
    if (pwl.includes(w))
      return `Mật khẩu không được chứa chuỗi dễ đoán (ví dụ: ${w})`;
  if (_hasSeq(pw))
    return "Mật khẩu không được chứa chuỗi liên tiếp (ví dụ: 1234, abcd)";
  if (username && pwl.includes(username.toLowerCase()))
    return "Mật khẩu không được chứa tên đăng nhập";
  const missing = [];
  if (!/[A-Z]/.test(pw)) missing.push("chữ hoa");
  if (!/[a-z]/.test(pw)) missing.push("chữ thường");
  if (!/[0-9]/.test(pw)) missing.push("chữ số");
  if (!/[^A-Za-z0-9]/.test(pw)) missing.push("ký tự đặc biệt");
  if (missing.length) return "Mật khẩu phải chứa: " + missing.join(", ");
  return null;
}

const SM = ["", "Yếu", "Trung bình", "Khá mạnh", "Mạnh"];
const SC = ["s0", "s1", "s2", "s3", "s4"];

export function strength(pw) {
  if (!pw) return 0;
  let s = 0;
  if (pw.length >= 8) s++;
  if (pw.length >= 12) s++;
  if (/[A-Z]/.test(pw) && /[a-z]/.test(pw)) s++;
  if (/[0-9]/.test(pw)) s++;
  if (/[^A-Za-z0-9]/.test(pw)) s++;
  return Math.min(4, s);
}

export const STRENGTH_LABEL = SM;
export const STRENGTH_CLASS = SC;
