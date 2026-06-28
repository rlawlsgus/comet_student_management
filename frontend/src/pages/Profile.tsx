import React, { useState, useEffect, useRef } from 'react';
import {
  Container,
  Paper,
  Typography,
  TextField,
  Button,
  Box,
  FormControl,
  InputLabel,
  Select,
  MenuItem,
  Alert,
  Divider,
  CircularProgress,
  OutlinedInput,
  Chip,
  Tabs,
  Tab,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  IconButton,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
} from '@mui/material';
import {
  Visibility as VisibilityIcon,
} from '@mui/icons-material';
import { useNavigate } from 'react-router-dom';
import { userAPI, subjectAPI, notificationAPI } from '../services/api';
import { useAuth } from '../contexts/AuthContext';
import { format } from 'date-fns';

interface Subject {
  id: number;
  name: string;
}

interface NotificationLog {
  id: number;
  sender_name: string;
  student_name: string;
  type_display: string;
  content: string;
  status: string;
  error_code: string | null;
  created_at: string;
}

interface ProfileData {
  username: string;
  name: string;
  role: 'ADMIN' | 'TEACHER' | 'ASSISTANT';
  currentPassword: string;
  newPassword: string;
  confirmNewPassword: string;
  subjects: number[];
}

const Profile: React.FC = () => {
  const { user, updateUser, logout } = useAuth();
  const [loading, setLoading] = useState(true);
  const [tabValue, setTabValue] = useState(0);
  const [notificationLogs, setNotificationLogs] = useState<NotificationLog[]>([]);
  const [loadingLogs, setLoadingLogs] = useState(false);
  const [page, setPage] = useState(1);
  const [hasMore, setHasMore] = useState(true);
  const [selectedLog, setSelectedLog] = useState<NotificationLog | null>(null);
  const [openLogDialog, setOpenLogDialog] = useState(false);

  const [availableSubjects, setAvailableSubjects] = useState<Subject[]>([]);
  const [profileData, setProfileData] = useState<ProfileData>({
    username: '',
    name: '',
    role: 'TEACHER',
    currentPassword: '',
    newPassword: '',
    confirmNewPassword: '',
    subjects: [],
  });
  const [error, setError] = useState<string>('');
  const [success, setSuccess] = useState<string>('');
  const navigate = useNavigate();
  const mountedRef = useRef(false);

  // 조교인지 확인
  const isAssistant = user?.role === 'ASSISTANT';

  // 컴포넌트 마운트 시 데이터 가져오기
  useEffect(() => {
    if (!mountedRef.current) {
      mountedRef.current = true;
      const init = async () => {
        try {
          const [profile, subjectsData] = await Promise.all([
            userAPI.getProfile(),
            subjectAPI.getSubjects()
          ]);
          
          setAvailableSubjects(subjectsData);
          
          const subjectIds = Array.isArray(profile.subjects)
            ? profile.subjects.map((s: any) => typeof s === 'object' ? s.id : s)
            : [];

          setProfileData(prev => ({
            ...prev,
            username: profile.username,
            name: profile.name,
            role: profile.role,
            subjects: subjectIds,
          }));
        } catch (err) {
          setError('정보를 불러오는 중 오류가 발생했습니다.');
        } finally {
          setLoading(false);
        }
      };

      init();
    }
  }, []);

  // 탭 변경 시 로그 가져오기
  useEffect(() => {
    if (tabValue === 1 && notificationLogs.length === 0) {
      fetchLogs(1);
    }
  }, [tabValue]);

  const fetchLogs = async (pageNum = 1) => {
    if (pageNum === 1) {
      setLoadingLogs(true);
      setNotificationLogs([]);
      setPage(1);
      setHasMore(true);
    }
    try {
      const response = await notificationAPI.getNotificationLogs(undefined, pageNum);
      const newLogs = response.results || [];
      if (pageNum === 1) {
        setNotificationLogs(newLogs);
      } else {
        setNotificationLogs(prev => [...prev, ...newLogs]);
      }
      setHasMore(response.next !== null);
      setPage(pageNum);
    } catch (err) {
      // 에러 처리 생략
    } finally {
      if (pageNum === 1) {
        setLoadingLogs(false);
      }
    }
  };

  const handleScroll = (e: React.UIEvent<HTMLDivElement>) => {
    const container = e.currentTarget;
    if (
      container.scrollHeight - container.scrollTop - container.clientHeight < 50 &&
      hasMore &&
      !loadingLogs
    ) {
      fetchLogs(page + 1);
    }
  };

  const handleTabChange = (event: React.SyntheticEvent, newValue: number) => {
    setTabValue(newValue);
  };

  const handleViewLog = (log: NotificationLog) => {
    setSelectedLog(log);
    setOpenLogDialog(true);
  };

  const handleChange = (e: any) => {
    const { name, value } = e.target;
    setProfileData(prev => ({
      ...prev,
      [name as string]: value,
    }));
  };

  const handleProfileUpdate = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setSuccess('');

    if (isAssistant) {
      setError('조교는 프로필 정보를 수정할 수 없습니다.');
      return;
    }

    try {
      const updateData = {
        name: profileData.name,
        role: profileData.role,
        subjects: profileData.subjects,
      };

      const updatedProfile = await userAPI.updateProfile(updateData);
      
      if (updateUser) {
        updateUser(updatedProfile);
      }

      setSuccess('프로필이 성공적으로 업데이트되었습니다.');
    } catch (err: any) {
      setError(err.message || '프로필 업데이트 중 오류가 발생했습니다.');
    }
  };

  const handlePasswordChange = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setSuccess('');

    if (profileData.newPassword !== profileData.confirmNewPassword) {
      setError('비밀번호가 일치하지 않습니다.');
      return;
    }

    if (profileData.newPassword.length < 8) {
      setError('새 비밀번호는 최소 8자 이상이어야 합니다.');
      return;
    }

    try {
      const passwordData = {
        old_password: profileData.currentPassword,
        new_password: profileData.newPassword,
        confirm_password: profileData.confirmNewPassword,
      };

      await userAPI.changePassword(passwordData);
      setSuccess('비밀번호가 성공적으로 변경되었습니다. 로그인 페이지로 이동합니다.');
      
      setProfileData(prev => ({
        ...prev,
        currentPassword: '',
        newPassword: '',
        confirmNewPassword: '',
      }));

      setTimeout(async () => {
        try {
          await logout();
          navigate('/login');
        } catch (err) {
          navigate('/login');
        }
      }, 2000);

    } catch (err: any) {
      setError(err.message || '비밀번호 변경 중 오류가 발생했습니다.');
    }
  };

  if (loading) {
    return (
      <Container maxWidth="md" sx={{ mt: 4, display: 'flex', justifyContent: 'center' }}>
        <CircularProgress />
      </Container>
    );
  }

  return (
    <Container maxWidth="md" sx={{ mt: 4 }}>
      <Paper sx={{ p: 4 }}>
        <Typography variant="h5" component="h1" gutterBottom align="center">
          프로필 관리
        </Typography>

        <Box sx={{ borderBottom: 1, borderColor: 'divider', mb: 3 }}>
          <Tabs value={tabValue} onChange={handleTabChange} centered>
            <Tab label="기본 정보" />
            <Tab label="알림톡 발송 이력" />
          </Tabs>
        </Box>

        {error && tabValue === 0 && (
          <Alert severity="error" sx={{ mb: 2 }}>
            {error}
          </Alert>
        )}

        {success && tabValue === 0 && (
          <Alert severity="success" sx={{ mb: 2 }}>
            {success}
          </Alert>
        )}

        {tabValue === 0 ? (
          <Box sx={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
            <Box>
              <Box component="form" onSubmit={handleProfileUpdate}>
                <Typography variant="h6" gutterBottom>
                  기본 정보
                </Typography>
                
                {isAssistant && (
                  <Alert severity="info" sx={{ mb: 2 }}>
                    조교는 프로필 정보를 수정할 수 없습니다.
                  </Alert>
                )}
                
                <TextField
                  fullWidth
                  label="아이디"
                  name="username"
                  value={profileData.username}
                  disabled
                  margin="normal"
                />
                
                <TextField
                  fullWidth
                  label="이름"
                  name="name"
                  value={profileData.name}
                  onChange={handleChange}
                  margin="normal"
                  required
                  disabled={isAssistant}
                />
                
                <FormControl fullWidth margin="normal">
                  <InputLabel>역할</InputLabel>
                  <Select
                    name="role"
                    value={profileData.role}
                    onChange={handleChange}
                    label="역할"
                    disabled={isAssistant || user?.role === 'TEACHER'}
                  >
                    <MenuItem value="ADMIN">관리자</MenuItem>
                    <MenuItem value="TEACHER">선생님</MenuItem>
                    <MenuItem value="ASSISTANT">조교</MenuItem>
                  </Select>
                </FormControl>

                <FormControl fullWidth margin="normal">
                  <InputLabel>과목 (다중 선택 가능)</InputLabel>
                  <Select
                    multiple
                    name="subjects"
                    value={profileData.subjects}
                    onChange={handleChange}
                    input={<OutlinedInput label="과목 (다중 선택 가능)" />}
                    renderValue={(selected) => (
                      <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.5 }}>
                        {(selected as number[]).map((value) => (
                          <Chip key={value} label={availableSubjects.find(s => s.id === value)?.name || value} />
                        ))}
                      </Box>
                    )}
                    disabled={isAssistant}
                  >
                    {availableSubjects.map((subject) => (
                      <MenuItem key={subject.id} value={subject.id}>
                        {subject.name}
                      </MenuItem>
                    ))}
                  </Select>
                </FormControl>

                {!isAssistant && (
                  <Button
                    type="submit"
                    variant="contained"
                    sx={{ mt: 2 }}
                  >
                    프로필 업데이트
                  </Button>
                )}
              </Box>
            </Box>

            <Divider sx={{ my: 2 }} />

            <Box>
              <Box component="form" onSubmit={handlePasswordChange}>
                <Typography variant="h6" gutterBottom>
                  비밀번호 변경
                </Typography>
                
                <TextField
                  fullWidth
                  label="현재 비밀번호"
                  name="currentPassword"
                  type="password"
                  value={profileData.currentPassword}
                  onChange={handleChange}
                  margin="normal"
                  required
                />
                
                <TextField
                  fullWidth
                  label="새 비밀번호"
                  name="newPassword"
                  type="password"
                  value={profileData.newPassword}
                  onChange={handleChange}
                  margin="normal"
                  required
                  helperText="최소 8자 이상 입력해주세요"
                />
                
                <TextField
                  fullWidth
                  label="새 비밀번호 확인"
                  name="confirmNewPassword"
                  type="password"
                  value={profileData.confirmNewPassword}
                  onChange={handleChange}
                  margin="normal"
                  required
                />

                <Button
                  type="submit"
                  variant="contained"
                  sx={{ mt: 2 }}
                >
                  비밀번호 변경
                </Button>
              </Box>
            </Box>
          </Box>
        ) : (
          <Box>
            <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 2 }}>
              <Typography variant="h6">발송 이력</Typography>
              <Button size="small" onClick={() => fetchLogs(1)} disabled={loadingLogs}>새로고침</Button>
            </Box>
            
            {loadingLogs ? (
              <Box sx={{ display: 'flex', justifyContent: 'center', p: 4 }}><CircularProgress /></Box>
            ) : notificationLogs.length > 0 ? (
              <>
                <TableContainer component={Paper} variant="outlined" sx={{ maxHeight: 600 }} onScroll={handleScroll}>
                  <Table stickyHeader size="small">
                    <TableHead>
                      <TableRow>
                        <TableCell>날짜</TableCell>
                        <TableCell>학생</TableCell>
                        <TableCell>유형</TableCell>
                        <TableCell>상태</TableCell>
                        <TableCell align="center">상세</TableCell>
                      </TableRow>
                    </TableHead>
                    <TableBody>
                      {notificationLogs.map((log) => (
                        <TableRow key={log.id}>
                          <TableCell sx={{ whiteSpace: 'nowrap' }}>
                            {format(new Date(log.created_at), 'yyyy-MM-dd HH:mm')}
                          </TableCell>
                          <TableCell>{log.student_name}</TableCell>
                          <TableCell>
                            <Chip label={log.type_display} size="small" variant="outlined" />
                          </TableCell>
                          <TableCell>
                            <Chip 
                              label={log.status === 'SUCCESS' ? '성공' : '실패'} 
                              size="small" 
                              color={log.status === 'SUCCESS' ? 'success' : 'error'} 
                            />
                          </TableCell>
                          <TableCell align="center">
                            <IconButton size="small" onClick={() => handleViewLog(log)}>
                              <VisibilityIcon fontSize="small" />
                            </IconButton>
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </TableContainer>
                {hasMore && (
                  <Box sx={{ display: 'flex', justifyContent: 'center', py: 1 }}>
                    <CircularProgress size={20} />
                  </Box>
                )}
              </>
            ) : (
              <Box sx={{ p: 4, textAlign: 'center' }}>
                <Typography color="text.secondary">발송 이력이 없습니다.</Typography>
              </Box>
            )}
          </Box>
        )}
      </Paper>

      {/* 상세 내용 다이얼로그 */}
      <Dialog open={openLogDialog} onClose={() => setOpenLogDialog(false)} maxWidth="sm" fullWidth>
        <DialogTitle>알림톡 발송 상세</DialogTitle>
        <DialogContent dividers>
          <Box sx={{ mb: 2 }}>
            <Typography variant="subtitle2" color="text.secondary">발송 일시</Typography>
            <Typography variant="body1">
              {selectedLog && format(new Date(selectedLog.created_at), 'yyyy년 MM월 dd일 HH시 mm분')}
            </Typography>
          </Box>
          <Box sx={{ mb: 2 }}>
            <Typography variant="subtitle2" color="text.secondary">학생</Typography>
            <Typography variant="body1">{selectedLog?.student_name}</Typography>
          </Box>
          <Box sx={{ mb: 2 }}>
            <Typography variant="subtitle2" color="text.secondary">유형</Typography>
            <Typography variant="body1">{selectedLog?.type_display}</Typography>
          </Box>
          <Box sx={{ mb: 2 }}>
            <Typography variant="subtitle2" color="text.secondary">전송 상태</Typography>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
              <Chip 
                label={selectedLog?.status === 'SUCCESS' ? '성공' : '실패'} 
                size="small" 
                color={selectedLog?.status === 'SUCCESS' ? 'success' : 'error'} 
              />
              {selectedLog?.error_code && (
                <Typography variant="caption" color="error">에러 코드: {selectedLog.error_code}</Typography>
              )}
            </Box>
          </Box>
          <Divider sx={{ my: 2 }} />
          <Box>
            <Typography variant="subtitle2" color="text.secondary" sx={{ mb: 1 }}>전송 내용</Typography>
            <Paper variant="outlined" sx={{ p: 2, bgcolor: '#f8f9fa', whiteSpace: 'pre-wrap', fontSize: '0.9rem' }}>
              {selectedLog?.content}
            </Paper>
          </Box>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setOpenLogDialog(false)}>닫기</Button>
        </DialogActions>
      </Dialog>
    </Container>
  );
};

export default Profile;
