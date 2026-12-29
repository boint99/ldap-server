import { useState, useEffect } from "react";
import { Card, Form, Input, Button, Typography, message } from "antd";
import { UserOutlined, LockOutlined } from "@ant-design/icons";
import { useNavigate } from "react-router-dom";
import { useDispatch } from "react-redux";
import { api } from "../../utils/api";
import { setAuth } from "../../store/authSlice";

export default function AdminLogin() {
  const navigate = useNavigate();
  const dispatch = useDispatch();
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    document.title = "CNTT - Quản Trị Hệ Thống";
  }, []);

  const onFinish = async (values) => {
    setLoading(true);
    try {
      const { data } = await api.post("/api/admin/login", values);
      if (data.success) {
        dispatch(setAuth(data.user));
        message.success("Đăng nhập thành công");
        navigate("/admin/dashboard", { replace: true });
      } else {
        message.error(data.message || "Đăng nhập thất bại");
      }
    } catch (_) {
      message.error("Không kết nối được backend");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div
      style={{
        minHeight: "100vh",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        background: "#f0f2f5",
        padding: 16,
      }}
    >
      <Card
        style={{
          width: "100%",
          maxWidth: 380,
          boxShadow: "0 8px 40px rgba(0,0,0,0.12)",
        }}
      >
        <div style={{ textAlign: "center", marginBottom: 24 }}>
          <img src="/images/logo-black.png" alt="logo" style={{ height: 44 }} />
          <Typography.Title
            level={4}
            style={{ marginTop: 12, marginBottom: 0 }}
          >
            CNTT - Quản Trị Hệ Thống
          </Typography.Title>
          <Typography.Text type="secondary">
            Đăng nhập bằng tài khoản AD
          </Typography.Text>
        </div>
        <Form layout="vertical" onFinish={onFinish} requiredMark={false}>
          <Form.Item
            name="username"
            label="Tên đăng nhập"
            rules={[{ required: true, message: "Nhập tên đăng nhập" }]}
          >
            <Input
              prefix={<UserOutlined />}
              placeholder="vd: admin"
              autoComplete="username"
            />
          </Form.Item>
          <Form.Item
            name="password"
            label="Mật khẩu"
            rules={[{ required: true, message: "Nhập mật khẩu" }]}
          >
            <Input.Password
              prefix={<LockOutlined />}
              placeholder="••••••••"
              autoComplete="current-password"
            />
          </Form.Item>
          <Form.Item style={{ marginBottom: 0 }}>
            <Button type="primary" htmlType="submit" block loading={loading}>
              Đăng nhập
            </Button>
          </Form.Item>
        </Form>
      </Card>
    </div>
  );
}
