import React from 'react';
import { render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import ProtectedRoute from '../src/components/ProtectedRoute';

const mockUseAuth = vi.fn();
vi.mock('../src/context/AuthContext', () => ({
  useAuth: () => mockUseAuth(),
}));

const mockCheckAdminAccess = vi.fn();
vi.mock('../src/services/userService', () => ({
  checkAdminAccess: () => mockCheckAdminAccess(),
}));

function renderProtected(initialEntry = '/dashboard', requireAdmin = false) {
  return render(
    <MemoryRouter initialEntries={[initialEntry]}>
      <Routes>
        <Route path="/login" element={<div>Login Page Target</div>} />
        <Route
          path="/dashboard"
          element={
            <ProtectedRoute requireAdmin={requireAdmin}>
              <div>Protected Content</div>
            </ProtectedRoute>
          }
        />
        <Route
          path="/admin"
          element={
            <ProtectedRoute requireAdmin={requireAdmin}>
              <div>Admin Console Content</div>
            </ProtectedRoute>
          }
        />
      </Routes>
    </MemoryRouter>
  );
}

describe('ProtectedRoute & Role Authorization', () => {
  it('shows session verification state while auth is hydrating', () => {
    mockUseAuth.mockReturnValue({
      user: null,
      loading: true,
      isAuthenticated: false,
      isAdmin: false,
    });
    renderProtected('/dashboard');
    expect(screen.getByText(/Verifying session/i)).toBeInTheDocument();
    expect(screen.queryByText('Protected Content')).not.toBeInTheDocument();
  });

  it('redirects unauthenticated users to /login', () => {
    mockUseAuth.mockReturnValue({
      user: null,
      loading: false,
      isAuthenticated: false,
      isAdmin: false,
    });
    renderProtected('/dashboard');
    expect(screen.getByText('Login Page Target')).toBeInTheDocument();
  });

  it('allows authenticated users to access standard protected routes', () => {
    mockUseAuth.mockReturnValue({
      user: { id: 'u1', full_name: 'Normal User', role: 'user' },
      loading: false,
      isAuthenticated: true,
      isAdmin: false,
    });
    renderProtected('/dashboard');
    expect(screen.getByText('Protected Content')).toBeInTheDocument();
  });

  it('denies normal users on admin-only routes', async () => {
    mockUseAuth.mockReturnValue({
      user: { id: 'u1', full_name: 'Normal User', role: 'user' },
      loading: false,
      isAuthenticated: true,
      isAdmin: false,
    });
    renderProtected('/admin', true);
    expect(await screen.findByText(/Admin Access Required/i)).toBeInTheDocument();
    expect(screen.queryByText('Admin Console Content')).not.toBeInTheDocument();
  });

  it('allows admin users only after authoritative server-side checkAdminAccess succeeds', async () => {
    mockUseAuth.mockReturnValue({
      user: { id: 'a1', full_name: 'Admin User', role: 'admin' },
      loading: false,
      isAuthenticated: true,
      isAdmin: true,
    });
    mockCheckAdminAccess.mockResolvedValueOnce({ success: true });
    renderProtected('/admin', true);
    await waitFor(() => {
      expect(screen.getByText('Admin Console Content')).toBeInTheDocument();
    });
    expect(mockCheckAdminAccess).toHaveBeenCalledTimes(1);
  });

  it('blocks admin route when server-side checkAdminAccess fails', async () => {
    mockUseAuth.mockReturnValue({
      user: { id: 'a2', full_name: 'Revoked Admin', role: 'admin' },
      loading: false,
      isAuthenticated: true,
      isAdmin: true,
    });
    mockCheckAdminAccess.mockRejectedValueOnce(new Error('403 Forbidden'));
    renderProtected('/admin', true);
    expect(await screen.findByText(/Admin Access Required/i)).toBeInTheDocument();
    expect(screen.queryByText('Admin Console Content')).not.toBeInTheDocument();
  });
});
