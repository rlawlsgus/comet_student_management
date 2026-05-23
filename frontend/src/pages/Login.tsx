import React, { useState } from 'react';
import { Box, TextField, Button, Typography, Container, Paper, Alert } from '@mui/material';
import { useNavigate, useLocation } from 'react-router-dom';
import { useAuth } from '../contexts/AuthContext';

const Login: React.FC = () => {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const navigate = useNavigate();
  const location = useLocation();
  const { login } = useAuth();

  // 로그인 후 리다이렉트할 경로 (기본값: 홈)
  const from = (location.state as any)?.from?.pathname || '/';

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setLoading(true);

    try {
      await login(username, password);
      // 로그인 성공 후 항상 대시보드로 이동
      navigate('/', { replace: true });
    } catch (err: any) {
      // 한국 시간 기준 현재 시간 체크
      const now = new Date();
      const utc = now.getTime() + (now.getTimezoneOffset() * 60000);
      const kstOffset = 9 * 60 * 60000;
      const kstDate = new Date(utc + kstOffset);
      
      const hours = kstDate.getHours();
      const minutes = kstDate.getMinutes();
      const totalMinutes = hours * 60 + minutes;
      
      // 01:30 ~ 09:00 사이인지 체크 (90분 ~ 540분)
      const isMaintenanceTime = totalMinutes >= 90 && totalMinutes <= 540;
      
      // 네트워크 에러(Fail to fetch 등)인 경우
      const isNetworkError = err.message?.toLowerCase().includes('fetch') || 
                             err.message?.toLowerCase().includes('network') ||
                             err.message?.toLowerCase().includes('failed to connect');

      if (isNetworkError) {
        if (isMaintenanceTime) {
          setError('서버 운영 시간이 아닙니다 (1:30~9:00)');
        } else {
          setError('서버 연결에 실패했습니다.');
        }
      } else {
        setError(err.message || '로그인에 실패했습니다.');
      }
    } finally {
      setLoading(false);
    }
  };

  return (
    <Container component="main" maxWidth="xs">
      <Box
        sx={{
          marginTop: 8,
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
        }}
      >
        <Paper elevation={3} sx={{ p: 4, width: '100%' }}>
          <Typography component="h1" variant="h5" align="center" gutterBottom>
            학생 관리 시스템
          </Typography>
          
          {error && (
            <Alert severity="error" sx={{ mb: 2 }}>
              {error}
            </Alert>
          )}

          <Box component="form" onSubmit={handleSubmit} sx={{ mt: 1 }}>
            <TextField
              margin="normal"
              required
              fullWidth
              id="username"
              label="아이디"
              name="username"
              autoComplete="username"
              autoFocus
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              disabled={loading}
            />
            <TextField
              margin="normal"
              required
              fullWidth
              name="password"
              label="비밀번호"
              type="password"
              id="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              disabled={loading}
            />
            <Button
              type="submit"
              fullWidth
              variant="contained"
              sx={{ mt: 3, mb: 2 }}
              disabled={loading}
            >
              {loading ? '로그인 중...' : '로그인'}
            </Button>
          </Box>
        </Paper>
      </Box>
    </Container>
  );
};

export default Login; 