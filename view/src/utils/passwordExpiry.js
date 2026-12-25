// Tiện ích hiển thị trạng thái hết hạn (backend đã tính sẵn status/expiry_date/days_left).
export function statusLabel(status, daysLeft) {
  if (status === "never") return { text: "Không hết hạn", color: "default" };
  if (status === "must_change") return { text: "Phải đổi lần đầu", color: "orange" };
  if (daysLeft == null) return { text: "—", color: "default" };
  if (daysLeft < 0) return { text: "Đã hết hạn", color: "red" };
  if (daysLeft <= 14) return { text: `Còn ${daysLeft} ngày`, color: "gold" };
  return { text: `Còn ${daysLeft} ngày`, color: "green" };
}
