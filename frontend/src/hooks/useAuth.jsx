import React, { createContext, useContext, useState, useEffect, useCallback } from 'react';
import { authApi } from '../services/api';

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(() => {
    try {
      const saved = localStorage.getItem('prodexa_user');
      return saved ? JSON.parse(saved) : null;
    } catch {
      return null;
    }
  });
  const [token, setToken] = useState(() => localStorage.getItem('prodexa_token'));
  const [loading, setLoading] = useState(Boolean(localStorage.getItem('prodexa_token')));

  const refreshUser = useCallback(async () => {
    const t = localStorage.getItem('prodexa_token');
    if (!t) {
      setUser(null);
      setLoading(false);
      return;
    }
    try {
      const me = await authApi.me();
      setUser(me);
      localStorage.setItem('prodexa_user', JSON.stringify(me));
    } catch {
      localStorage.removeItem('prodexa_token');
      localStorage.removeItem('prodexa_user');
      setToken(null);
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refreshUser();
  }, [refreshUser]);

  const setSession = (data) => {
    localStorage.setItem('prodexa_token', data.access_token);
    localStorage.setItem('prodexa_user', JSON.stringify(data.user));
    setToken(data.access_token);
    setUser(data.user);
  };

  const login = async (email, password) => {
    const data = await authApi.login({ email, password });
    setSession(data);
    return data.user;
  };

  const register = async (fullName, email, password) => {
    const data = await authApi.register({ full_name: fullName, email, password });
    setSession(data);
    return data.user;
  };

  const logout = () => {
    localStorage.removeItem('prodexa_token');
    localStorage.removeItem('prodexa_user');
    setToken(null);
    setUser(null);
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        token,
        loading,
        isAuthenticated: Boolean(user && token),
        isAdmin: user?.role === 'admin',
        login,
        register,
        logout,
        refreshUser,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
