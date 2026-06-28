import React, { useState, useEffect } from 'react';
import {
  Container,
  Paper,
  Typography,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Button,
  Box,
  IconButton,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  Alert,
  CircularProgress,
  Snackbar,
  Chip,
  Divider,
} from '@mui/material';
import { 
  Edit as EditIcon, 
  Delete as DeleteIcon,
  Visibility as VisibilityIcon,
  Chat as ChatIcon,
} from '@mui/icons-material';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../contexts/AuthContext';
import { userAPI, notificationAPI } from '../services/api';
import { format } from 'date-fns';

interface User {
  id: number;
  username: string;
  name: string;
  role: 'ADMIN' | 'TEACHER' | 'ASSISTANT';
  subjects: { id: number; name: string }[];
  date_joined: string;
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

const UserList: React.FC = () => {
  const navigate = useNavigate();
  const { user: currentUser } = useAuth();
  const [users, setUsers] = useState<User[]>([]);
  const [loading, setLoading] = useState(true);
  
  // 삭제 관련
  const [deleteDialogOpen, setDeleteDialogOpen] = useState(false);
  const [selectedUser, setSelectedUser] = useState<User | null>(null);
  
  // 이력 관련
  const [historyDialogOpen, setHistoryDialogOpen] = useState(false);
  const [notificationLogs, setNotificationLogs] = useState<NotificationLog[]>([]);
  const [loadingLogs, setLoadingLogs] = useState(false);
  const [page, setPage] = useState(1);
  const [hasMore, setHasMore] = useState(true);
  const [clearLogsDialogOpen, setClearLogsDialogOpen] = useState(false);
  const [clearingLogs, setClearingLogs] = useState(false);
  
  // 이력 상세 관련
  const [selectedLog, setSelectedLog] = useState<NotificationLog | null>(null);
  const [openLogDialog, setOpenLogDialog] = useState(false);

  const [snackbar, setSnackbar] = useState<{
    open: boolean;
    message: string;
    severity: 'success' | 'error' | 'info' | 'warning';
  }>({
    open: false,
    message: '',
    severity: 'success',
  });

  useEffect(() => {
    fetchUsers();
  }, []);

  const fetchUsers = async () => {
    try {
      const response = await userAPI.getUsers();
      setUsers(response);
    } catch (error) {

    } finally {
      setLoading(false);
    }
  };

  const handleEdit = (user: User) => {
    navigate(`/users/${user.id}/edit`);
  };

  const handleDelete = (user: User) => {
    setSelectedUser(user);
    setDeleteDialogOpen(true);
  };

  const handleViewHistory = async (user: User) => {
    setSelectedUser(user);
    setHistoryDialogOpen(true);
    setLoadingLogs(true);
    setNotificationLogs([]);
    setPage(1);
    setHasMore(true);
    try {
      const response = await notificationAPI.getNotificationLogs(user.id, 1);
      const newLogs = response.results || [];
      setNotificationLogs(newLogs);
      setHasMore(response.next !== null);
    } catch (err) {
      // 에러 처리 생략
    } finally {
      setLoadingLogs(false);
    }
  };

  const loadMoreLogs = async () => {
    if (!selectedUser || loadingLogs || !hasMore) return;
    
    const nextPage = page + 1;
    try {
      const response = await notificationAPI.getNotificationLogs(selectedUser.id, nextPage);
      const newLogs = response.results || [];
      setNotificationLogs(prev => [...prev, ...newLogs]);
      setHasMore(response.next !== null);
      setPage(nextPage);
    } catch (err) {
      // 에러 처리 생략
    }
  };

  const handleScroll = (e: React.UIEvent<HTMLDivElement>) => {
    const container = e.currentTarget;
    if (
      container.scrollHeight - container.scrollTop - container.clientHeight < 50 &&
      hasMore &&
      !loadingLogs
    ) {
      loadMoreLogs();
    }
  };

  const handleViewLogDetail = (log: NotificationLog) => {
    setSelectedLog(log);
    setOpenLogDialog(true);
  };

  const handleClearLogs = async () => {
    try {
      setClearingLogs(true);
      const response = await notificationAPI.clearNotificationLogs();
      setSnackbar({
        open: true,
        message: response.detail || '모든 알림톡 발송 이력이 초기화되었습니다.',
        severity: 'success'
      });
      setNotificationLogs([]);
    } catch (error: any) {
      setSnackbar({
        open: true,
        message: error.message || '발송 이력 초기화에 실패했습니다.',
        severity: 'error'
      });
    } finally {
      setClearingLogs(false);
      setClearLogsDialogOpen(false);
    }
  };

  const confirmDelete = async () => {
    if (!selectedUser) return;

    try {
      const response = await userAPI.deleteUser(selectedUser.id);
      setUsers(users.filter(user => user.id !== selectedUser.id));
      
      setSnackbar({
        open: true,
        message: response.message || '회원이 성공적으로 삭제되었습니다.',
        severity: 'success'
      });
    } catch (error: any) {
      // 에러 메시지 처리
      let errorMessage = '회원 삭제에 실패했습니다.';
      
      if (error.message) {
        if (typeof error.message === 'string') {
          errorMessage = error.message;
        } else if (error.message.detail) {
          errorMessage = error.message.detail;
        } else if (error.message.error) {
          errorMessage = error.message.error;
        }
      }
      
      setSnackbar({
        open: true,
        message: errorMessage,
        severity: 'error'
      });
    } finally {
      setDeleteDialogOpen(false);
      setSelectedUser(null);
    }
  };

  const handleSnackbarClose = () => {
    setSnackbar(prev => ({ ...prev, open: false }));
  };

  const getRoleDisplay = (role: string) => {
    const roles = {
      'ADMIN': '관리자',
      'TEACHER': '선생님',
      'ASSISTANT': '조교',
    };
    return roles[role as keyof typeof roles] || role;
  };

  const canEdit = currentUser?.role !== 'ASSISTANT';

  if (loading) {
    return (
      <Container maxWidth="lg" sx={{ mt: 4, textAlign: 'center' }}>
        <CircularProgress />
        <Typography variant="body1" sx={{ mt: 2 }}>
          회원 목록을 불러오는 중...
        </Typography>
      </Container>
    );
  }

  return (
    <Container maxWidth="lg" sx={{ mt: 4 }}>
      <Box sx={{ display: 'flex', justifyContent: 'space-between', mb: 3, alignItems: 'center' }}>
        <Typography variant="h5" component="h1">
          회원 목록
        </Typography>
        <Box sx={{ display: 'flex', gap: 1 }}>
          {currentUser?.role === 'ADMIN' && (
            <Button
              variant="outlined"
              color="error"
              onClick={() => setClearLogsDialogOpen(true)}
            >
              발송 이력 초기화
            </Button>
          )}
          {canEdit && (
            <Button
              variant="contained"
              color="primary"
              onClick={() => navigate('/register')}
            >
              회원 등록
            </Button>
          )}
        </Box>
      </Box>

      <TableContainer component={Paper} sx={{ maxHeight: 800 }}>
        <Table stickyHeader>
          <TableHead>
            <TableRow>
              <TableCell>ID</TableCell>
              <TableCell>아이디</TableCell>
              <TableCell>이름</TableCell>
              <TableCell>역할</TableCell>
              <TableCell>과목</TableCell>
              <TableCell>가입일</TableCell>
              <TableCell>발송이력</TableCell>
              {canEdit && <TableCell>관리</TableCell>}
            </TableRow>
          </TableHead>
          <TableBody>
            {users.map((user) => (
              <TableRow key={user.id}>
                <TableCell>{user.id}</TableCell>
                <TableCell>{user.username}</TableCell>
                <TableCell>{user.name}</TableCell>
                <TableCell>{getRoleDisplay(user.role)}</TableCell>
                <TableCell>
                  <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.5 }}>
                    {user.subjects && user.subjects.length > 0 ? (
                      user.subjects.map((subject) => (
                        <Chip key={subject.id} label={subject.name} size="small" variant="outlined" />
                      ))
                    ) : (
                      <Typography variant="body2" color="text.secondary">-</Typography>
                    )}
                  </Box>
                </TableCell>
                <TableCell>
                  {new Date(user.date_joined).toLocaleDateString('ko-KR')}
                </TableCell>
                <TableCell>
                  <IconButton
                    color="info"
                    onClick={() => handleViewHistory(user)}
                    size="small"
                    title="알림톡 발송 이력 보기"
                  >
                    <ChatIcon />
                  </IconButton>
                </TableCell>
                {canEdit && (
                  <TableCell>
                    <IconButton
                      color="primary"
                      onClick={() => handleEdit(user)}
                      size="small"
                    >
                      <EditIcon />
                    </IconButton>
                    <IconButton
                      color="error"
                      onClick={() => handleDelete(user)}
                      size="small"
                    >
                      <DeleteIcon />
                    </IconButton>
                  </TableCell>
                )}
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </TableContainer>

      {/* 발송 이력 다이얼로그 */}
      <Dialog
        open={historyDialogOpen}
        onClose={() => setHistoryDialogOpen(false)}
        maxWidth="md"
        fullWidth
      >
        <DialogTitle>
          {selectedUser?.name}님의 알림톡 발송 이력
        </DialogTitle>
        <DialogContent dividers>
          {loadingLogs ? (
            <Box sx={{ display: 'flex', justifyContent: 'center', p: 4 }}><CircularProgress /></Box>
          ) : notificationLogs.length > 0 ? (
            <>
              <TableContainer component={Paper} variant="outlined" sx={{ maxHeight: 500 }} onScroll={handleScroll}>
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
                          <IconButton size="small" onClick={() => handleViewLogDetail(log)}>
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
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setHistoryDialogOpen(false)}>닫기</Button>
        </DialogActions>
      </Dialog>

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
            <Typography variant="subtitle2" color="text.secondary">발송자</Typography>
            <Typography variant="body1">{selectedLog?.sender_name}</Typography>
          </Box>
          <Box sx={{ mb: 2 }}>
            <Typography variant="subtitle2" color="text.secondary">수신 학생</Typography>
            <Typography variant="body1">{selectedLog?.student_name}</Typography>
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

      {/* 발송 이력 초기화 확인 다이얼로그 */}
      <Dialog
        open={clearLogsDialogOpen}
        onClose={() => !clearingLogs && setClearLogsDialogOpen(false)}
      >
        <DialogTitle>알림톡 발송 이력 초기화</DialogTitle>
        <DialogContent>
          <Typography>
            정말로 모든 알림톡 발송 이력을 <strong>영구적으로 삭제</strong>하시겠습니까?<br />
            이 작업은 되돌릴 수 없으며, 데이터베이스 용량 최적화를 위해 이력이 전부 초기화됩니다.
          </Typography>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setClearLogsDialogOpen(false)} disabled={clearingLogs}>
            취소
          </Button>
          <Button onClick={handleClearLogs} color="error" variant="contained" disabled={clearingLogs}>
            {clearingLogs ? '초기화 중...' : '영구 삭제'}
          </Button>
        </DialogActions>
      </Dialog>

      <Dialog
        open={deleteDialogOpen}
        onClose={() => setDeleteDialogOpen(false)}
        maxWidth="sm"
        fullWidth
      >
        <DialogTitle>회원 삭제 확인</DialogTitle>
        <DialogContent>
          <Alert severity="warning" sx={{ mb: 2 }}>
            이 작업은 되돌릴 수 없습니다.
          </Alert>
          <Typography>
            <strong>{selectedUser?.name}</strong>님을 정말 삭제하시겠습니까?
          </Typography>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setDeleteDialogOpen(false)} variant="outlined">
            취소
          </Button>
          <Button onClick={confirmDelete} color="error" variant="contained">
            삭제
          </Button>
        </DialogActions>
      </Dialog>

      <Snackbar
        open={snackbar.open}
        autoHideDuration={6000}
        onClose={handleSnackbarClose}
        anchorOrigin={{ vertical: 'top', horizontal: 'center' }}
      >
        <Alert onClose={handleSnackbarClose} severity={snackbar.severity} sx={{ width: '100%' }}>
          {snackbar.message}
        </Alert>
      </Snackbar>
    </Container>
  );
};

export default UserList;