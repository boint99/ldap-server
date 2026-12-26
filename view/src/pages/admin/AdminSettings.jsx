import { useEffect, useState } from "react";
import {
  Card,
  Form,
  Switch,
  Input,
  InputNumber,
  Button,
  Space,
  Skeleton,
  message,
  Divider,
  Typography,
} from "antd";
import { SendOutlined, SaveOutlined } from "@ant-design/icons";
import { useDispatch } from "react-redux";
import { api } from "../../utils/api";
import { setSettings } from "../../store/adminSlice";

export default function AdminSettings() {
  const dispatch = useDispatch();
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [notifying, setNotifying] = useState(false);
  const [initialValues, setInitialValues] = useState(null);

  useEffect(() => {
    (async () => {
      const { ok, data } = await api.get("/api/admin/settings");
      if (ok && data.success) {
        dispatch(setSettings(data.settings));
        // Nạp giá trị qua initialValues (Form chỉ mount sau khi load xong) —
        // tránh gọi form.setFieldsValue khi Form chưa gắn (cảnh báo useForm).
        setInitialValues({
          notify_enabled: data.settings.notify_enabled === "true",
          notify_days: data.settings.notify_days,
          notify_hour: Number(data.settings.notify_hour || 8),
          app_url: data.settings.app_url,
        });
      } else {
        message.error("Không tải được cài đặt");
      }
      setLoading(false);
    })();
  }, [dispatch]);

  const onSave = async (values) => {
    setSaving(true);
    const payload = {
      notify_enabled: values.notify_enabled ? "true" : "false",
      notify_days: values.notify_days,
      notify_hour: String(values.notify_hour),
      app_url: values.app_url,
    };
    const { ok, data } = await api.post("/api/admin/settings", payload);
    if (ok && data.success) message.success("Đã lưu cài đặt");
    else message.error("Lưu thất bại");
    setSaving(false);
  };

  const notifyNow = async () => {
    setNotifying(true);
    const { ok, data } = await api.post("/api/admin/notify-expiring-now", {});
    if (ok && data.success) message.success(`Đã gửi ${data.sent} email nhắc`);
    else message.error("Gửi thất bại");
    setNotifying(false);
  };

  if (loading) {
    return (
      <Card title="Cài đặt thông báo">
        <Skeleton active />
      </Card>
    );
  }

  return (
    <Card title="Cài đặt thông báo email" style={{ maxWidth: 640 }}>
      <Form layout="vertical" onFinish={onSave} initialValues={initialValues}>
        <Form.Item
          name="notify_enabled"
          label="Tự động gửi email nhắc hết hạn"
          valuePropName="checked"
        >
          <Switch />
        </Form.Item>
        <Form.Item
          name="notify_days"
          label="Các mốc ngày nhắc (cách nhau dấu phẩy)"
          extra="Ví dụ: 14,7,1 — nhắc khi còn đúng 14, 7, 1 ngày"
          rules={[{ required: true, message: "Nhập ít nhất một mốc ngày" }]}
        >
          <Input placeholder="14,7,1" style={{ maxWidth: 220 }} />
        </Form.Item>
        <Form.Item name="notify_hour" label="Giờ gửi hàng ngày (0–23)">
          <InputNumber min={0} max={23} style={{ width: 120 }} />
        </Form.Item>
        <Form.Item
          name="app_url"
          label="URL"
          rules={[{ required: true, message: "Nhập URL" }]}
        >
          <Input placeholder="http://server" />
        </Form.Item>
        <Form.Item>
          <Button
            type="primary"
            htmlType="submit"
            icon={<SaveOutlined />}
            loading={saving}
          >
            Lưu cài đặt
          </Button>
        </Form.Item>
      </Form>

      <Divider />
      <Space direction="vertical">
        <Typography.Text type="secondary">
          Chạy ngay tác vụ gửi email nhắc (không chờ đến giờ hẹn) để kiểm tra.
        </Typography.Text>
        <Button icon={<SendOutlined />} loading={notifying} onClick={notifyNow}>
          Gửi nhắc ngay
        </Button>
      </Space>
    </Card>
  );
}
