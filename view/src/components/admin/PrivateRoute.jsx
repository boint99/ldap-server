import { useEffect, useState } from "react";
import { Navigate } from "react-router-dom";
import { useDispatch } from "react-redux";
import { Spin } from "antd";
import { api } from "../../utils/api";
import { setAuth, clearAuth } from "../../store/authSlice";

export default function PrivateRoute({ children }) {
  const dispatch = useDispatch();
  const [state, setState] = useState("checking"); // checking | ok | no

  useEffect(() => {
    let active = true;
    (async () => {
      const { ok, data } = await api.get("/api/admin/me");
      if (!active) return;
      if (ok && data.success) {
        dispatch(setAuth(data.user));
        setState("ok");
      } else {
        dispatch(clearAuth());
        setState("no");
      }
    })();
    return () => {
      active = false;
    };
  }, [dispatch]);

  if (state === "checking") {
    return (
      <div style={{ display: "flex", justifyContent: "center", alignItems: "center", height: "100vh" }}>
        <Spin size="large" />
      </div>
    );
  }
  if (state === "no") return <Navigate to="/admin/login" replace />;
  return children;
}
