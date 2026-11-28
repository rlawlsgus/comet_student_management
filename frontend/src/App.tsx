import React, { lazy, Suspense } from 'react';
import { BrowserRouter as Router, Routes, Route, Navigate } from 'react-router-dom';
import { ThemeProvider, CssBaseline, Box, CircularProgress } from '@mui/material';
import theme from './styles/theme';
import { AuthProvider } from './contexts/AuthContext';
import ProtectedRoute from './components/ProtectedRoute';
import Layout from './components/Layout';
import Login from './pages/Login';

// 페이지별로 JS 를 나눠서 처음 접속(로그인 화면) 때 받는 파일 크기를 줄인다.
const Dashboard = lazy(() => import('./pages/Dashboard'));
const Register = lazy(() => import('./pages/Register'));
const Profile = lazy(() => import('./pages/Profile'));
const UserList = lazy(() => import('./pages/UserList'));
const UserEdit = lazy(() => import('./pages/UserEdit'));
const ClassList = lazy(() => import('./pages/ClassList'));
const ClassForm = lazy(() => import('./pages/ClassForm'));
const StudentList = lazy(() => import('./pages/StudentList'));
const StudentForm = lazy(() => import('./pages/StudentForm'));
const StudentManagement = lazy(() => import('./pages/StudentManagement'));
const SubjectList = lazy(() => import('./pages/SubjectList'));

const PageLoading: React.FC = () => (
  <Box sx={{ display: 'flex', justifyContent: 'center', mt: 8 }}>
    <CircularProgress />
  </Box>
);
import './styles/App.css';

const App: React.FC = () => {
  return (
    <ThemeProvider theme={theme}>
      <CssBaseline />
      <AuthProvider>
        <Router>
          <Suspense fallback={<PageLoading />}>
          <Routes>
            <Route path="/login" element={<Login />} />
            <Route path="/" element={
              <ProtectedRoute>
                <Layout />
              </ProtectedRoute>
            }>
              <Route index element={<Dashboard />} />
              {/* 관리자만 접근 가능한 페이지들 */}
              <Route path="subjects" element={
                <ProtectedRoute allowedRoles={['ADMIN']}>
                  <SubjectList />
                </ProtectedRoute>
              } />
              <Route path="users" element={
                <ProtectedRoute allowedRoles={['ADMIN', 'TEACHER']}>
                  <UserList />
                </ProtectedRoute>
              } />
              <Route path="users/:id/edit" element={
                <ProtectedRoute allowedRoles={['ADMIN', 'TEACHER']}>
                  <UserEdit />
                </ProtectedRoute>
              } />
              <Route path="register" element={
                <ProtectedRoute allowedRoles={['ADMIN', 'TEACHER']}>
                  <Register />
                </ProtectedRoute>
              } />
              {/* 모든 인증된 사용자가 접근 가능한 페이지들 */}
              <Route path="profile" element={<Profile />} />
              <Route path="classes" element={<ClassList />} />
              <Route path="classes/new" element={
                <ProtectedRoute allowedRoles={['ADMIN', 'TEACHER']}>
                  <ClassForm />
                </ProtectedRoute>
              } />
              <Route path="classes/:id/edit" element={
                <ProtectedRoute allowedRoles={['ADMIN', 'TEACHER']}>
                  <ClassForm />
                </ProtectedRoute>
              } />
              <Route path="students" element={<StudentList />} />
              <Route path="students/new" element={
                <ProtectedRoute allowedRoles={['ADMIN', 'TEACHER']}>
                  <StudentForm />
                </ProtectedRoute>
              } />
              <Route path="students/:id/edit" element={
                <ProtectedRoute allowedRoles={['ADMIN', 'TEACHER']}>
                  <StudentForm />
                </ProtectedRoute>
              } />
              <Route path="students/:id/management" element={
                <ProtectedRoute allowedRoles={['ADMIN', 'TEACHER', 'ASSISTANT']}>
                  <StudentManagement />
                </ProtectedRoute>
              } />
            </Route>
            {/* 기본 경로를 로그인으로 리다이렉트 */}
            <Route path="*" element={<Navigate to="/login" replace />} />
          </Routes>
          </Suspense>
        </Router>
      </AuthProvider>
    </ThemeProvider>
  );
};

export default App;
