import React, { createContext, useContext, useEffect, useState } from 'react';
import {
  INITIAL_ANALYSES,
  INITIAL_NOTIFICATIONS,
  INITIAL_REPORTS,
  INITIAL_USERS,
} from '../data/mockData';
import { runJobAnalysis } from '../utils/analyzer';

const STORAGE_KEYS = {
  analyses: 'jobshield_analyses_v1',
  reports: 'jobshield_reports_v1',
  notifications: 'jobshield_notifications_v1',
  users: 'jobshield_users_v1',
};

function readStorage(key, fallback) {
  try {
    const raw = localStorage.getItem(key);
    return raw ? JSON.parse(raw) : fallback;
  } catch {
    return fallback;
  }
}

const DataContext = createContext(null);

export function DataProvider({ children }) {
  const [analyses, setAnalyses] = useState(() =>
    readStorage(STORAGE_KEYS.analyses, INITIAL_ANALYSES)
  );
  const [reports, setReports] = useState(() =>
    readStorage(STORAGE_KEYS.reports, INITIAL_REPORTS)
  );
  const [notifications, setNotifications] = useState(() =>
    readStorage(STORAGE_KEYS.notifications, INITIAL_NOTIFICATIONS)
  );
  const [users, setUsers] = useState(() =>
    readStorage(STORAGE_KEYS.users, INITIAL_USERS)
  );

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEYS.analyses, JSON.stringify(analyses));
    } catch {}
  }, [analyses]);

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEYS.reports, JSON.stringify(reports));
    } catch {}
  }, [reports]);

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEYS.notifications, JSON.stringify(notifications));
    } catch {}
  }, [notifications]);

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEYS.users, JSON.stringify(users));
    } catch {}
  }, [users]);

  const analyzeJob = (input) => {
    const result = runJobAnalysis(input);
    setAnalyses((prev) => [result, ...prev]);
    // Push matching alert notification
    const newNotif = {
      id: `ntf-${Date.now().toString().slice(-5)}`,
      title:
        result.riskScore >= 70
          ? 'High-Risk Scam Detected'
          : result.riskScore >= 40
          ? 'Suspicious Posting Flagged'
          : 'Scan Complete: Potentially Genuine',
      message: `"${result.jobTitle}" at ${result.companyName} scored ${result.riskScore}/100 (${result.classification}).`,
      type: result.riskScore >= 70 ? 'danger' : result.riskScore >= 40 ? 'warning' : 'success',
      read: false,
      createdAt: result.analyzedAt,
      link: `/results/${result.id}`,
    };
    setNotifications((prev) => [newNotif, ...prev]);
    return result;
  };

  const getAnalysisById = (id) => analyses.find((a) => a.id === id) || null;

  const submitReport = ({ scanId, reason, details, reportedBy, reporterEmail }) => {
    const scan = analyses.find((a) => a.id === scanId);
    const newReport = {
      id: `rep-${Date.now().toString().slice(-4)}`,
      scanId,
      jobTitle: scan?.jobTitle || 'Reported Listing',
      companyName: scan?.companyName || 'Unknown Company',
      reportedBy: reportedBy || 'JobShield User',
      reporterEmail: reporterEmail || 'user@example.com',
      riskScore: scan?.riskScore ?? 75,
      reason,
      details,
      status: 'Pending',
      submittedAt: new Date().toISOString(),
      adminNotes: '',
    };
    setReports((prev) => [newReport, ...prev]);
    setAnalyses((prev) =>
      prev.map((a) => (a.id === scanId ? { ...a, reported: true } : a))
    );
    setNotifications((prev) => [
      {
        id: `ntf-${Date.now().toString().slice(-5)}`,
        title: 'Report Submitted Successfully',
        message: `Your report for "${newReport.jobTitle}" (${newReport.companyName}) is queued for admin review.`,
        type: 'info',
        read: false,
        createdAt: new Date().toISOString(),
        link: `/results/${scanId}`,
      },
      ...prev,
    ]);
    return newReport;
  };

  const updateReportStatus = (reportId, status) => {
    setReports((prev) =>
      prev.map((r) => (r.id === reportId ? { ...r, status } : r))
    );
  };

  const updateReportNotes = (reportId, adminNotes) => {
    setReports((prev) =>
      prev.map((r) => (r.id === reportId ? { ...r, adminNotes } : r))
    );
  };

  const markNotificationRead = (id) => {
    setNotifications((prev) =>
      prev.map((n) => (n.id === id ? { ...n, read: true } : n))
    );
  };

  const markAllNotificationsRead = () => {
    setNotifications((prev) => prev.map((n) => ({ ...n, read: true })));
  };

  const deleteNotification = (id) => {
    setNotifications((prev) => prev.filter((n) => n.id !== id));
  };

  const toggleUserStatus = (userId) => {
    setUsers((prev) =>
      prev.map((u) =>
        u.id === userId
          ? { ...u, status: u.status === 'Suspended' ? 'Active' : 'Suspended' }
          : u
      )
    );
  };

  const unreadCount = notifications.filter((n) => !n.read).length;

  return (
    <DataContext.Provider
      value={{
        analyses,
        reports,
        notifications,
        users,
        unreadCount,
        analyzeJob,
        getAnalysisById,
        submitReport,
        updateReportStatus,
        updateReportNotes,
        markNotificationRead,
        markAllNotificationsRead,
        deleteNotification,
        toggleUserStatus,
      }}
    >
      {children}
    </DataContext.Provider>
  );
}

export function useData() {
  const ctx = useContext(DataContext);
  if (!ctx) throw new Error('useData must be used inside DataProvider');
  return ctx;
}
