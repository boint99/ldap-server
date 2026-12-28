// Lưu/đọc bộ lọc của các trang (localStorage) để user quay lại không bị mất.
// Bọc try/catch vì localStorage có thể ném lỗi (chế độ riêng tư, bị chặn...).

export function loadJSON(key, fallback) {
  try {
    const s = localStorage.getItem(key);
    return s ? JSON.parse(s) : fallback;
  } catch {
    return fallback;
  }
}

export function saveJSON(key, value) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    /* bỏ qua: không được phép ghi cũng không sao */
  }
}
