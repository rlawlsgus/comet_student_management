import React, { useState, useEffect } from 'react';
import {
  Box,
  Container,
  Typography,
  Paper,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Button,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  TextField,
  FormControl,
  InputLabel,
  Select,
  MenuItem,
  Alert,
  Checkbox,
  FormControlLabel,
  Snackbar,
  Divider,
  Slider,
  Chip,
  IconButton,
  Tooltip,
  CircularProgress,
} from '@mui/material';
import { DatePicker } from '@mui/x-date-pickers/DatePicker';
import { LocalizationProvider } from '@mui/x-date-pickers/LocalizationProvider';
import { AdapterDateFns } from '@mui/x-date-pickers/AdapterDateFns';
import { format } from 'date-fns';
import { useParams, useNavigate, useLocation } from 'react-router-dom';
import DeleteIcon from '@mui/icons-material/Delete';
import SendIcon from '@mui/icons-material/Send';
import EventNoteIcon from '@mui/icons-material/EventNote';
import ChevronLeftIcon from '@mui/icons-material/ChevronLeft';
import ChevronRightIcon from '@mui/icons-material/ChevronRight';
import { studentAPI, attendanceAPI, examAPI, notificationAPI } from '../services/api';
import { useAuth } from '../contexts/AuthContext';

interface Student {
  id: number;
  name: string;
  classes: { id: number; name: string }[];
  school?: string;
  parent_phone: string;
  student_phone?: string;
}

interface Attendance {
  id: number;
  date: string;
  class_type: string;
  class_type_display: string;
  content: string;
  is_late: boolean;
  homework_completion: number;
  homework_accuracy: number;
  class_info_name?: string;
  class_info: number;
}

interface Exam {
  id: number;
  name: string;
  category: string;
  category_display: string;
  score?: number;
  max_score?: number;
  grade?: string;
  comment?: string;
  is_unsubmitted?: boolean;
  exam_date: string;
  attendance: number;
  class_info?: number;
}

interface ExamAverage {
  name: string;
  average_score: number;
  max_score: number;
  category: string;
}

interface SupplementaryRecord {
  id: number;
  date_info: string;
  content: string;
  created_at: string;
}

const StudentManagement: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const location = useLocation();

  const state = location.state as { filteredStudentIds?: number[] } | null;
  const filteredStudentIds = state?.filteredStudentIds || [];
  const currentStudentId = Number(id);
  const currentIndex = filteredStudentIds.indexOf(currentStudentId);

  const hasPrev = currentIndex > 0;
  const prevStudentId = hasPrev ? filteredStudentIds[currentIndex - 1] : null;

  const hasNext = currentIndex !== -1 && currentIndex < filteredStudentIds.length - 1;
  const nextStudentId = hasNext ? filteredStudentIds[currentIndex + 1] : null;

  const handleNavigateToStudent = (targetId: number) => {
    navigate(`/students/${targetId}/management`, { state: { filteredStudentIds } });
  };

  const { user: currentUser } = useAuth();
  const [student, setStudent] = useState<Student | null>(null);
  const [attendances, setAttendances] = useState<Attendance[]>([]);
  const [exams, setExams] = useState<Exam[]>([]);
  const [examAverages, setExamAverages] = useState<ExamAverage[]>([]);
  const [supplementaryRecords, setSupplementaryRecords] = useState<SupplementaryRecord[]>([]);
  const [selectedClassId, setSelectedClassId] = useState<number | 'all'>('all');
  const [openAttendanceDialog, setOpenAttendanceDialog] = useState(false);
  const [openExamDialog, setOpenExamDialog] = useState(false);
  const [openDeleteAttendanceDialog, setOpenDeleteAttendanceDialog] = useState(false);
  const [openDeleteExamDialog, setOpenDeleteExamDialog] = useState(false);
  const [openSendDialog, setOpenSendDialog] = useState(false);
  const [useSubjectAverage, setUseSubjectAverage] = useState<boolean>(false);
  const [sendTargets, setSendTargets] = useState<any[]>([]);
  const [loadingSendData, setLoadingSendData] = useState(false);
  const [openSupplementaryDialog, setOpenSupplementaryDialog] = useState(false);
  const [supplementaryData, setSupplementaryData] = useState({
    date: new Date(),
    hour: '15',
    minute: '00',
    content: '',
  });
  const [error, setError] = useState<string>('');
  const [loading, setLoading] = useState(true);
  const [selectedAttendances, setSelectedAttendances] = useState<number[]>([]);
  const [selectedExams, setSelectedExams] = useState<number[]>([]);
  const [snackbar, setSnackbar] = useState<{ open: boolean; message: string; severity: 'success' | 'error' }>({
    open: false,
    message: '',
    severity: 'success',
  });
  const [newAttendance, setNewAttendance] = useState({
    date: new Date(),
    class_type: 'REGULAR',
    content: '',
    is_late: 'false' as string,
    homework_completion: 100,
    homework_accuracy: 100,
    class_info: null as number | null,
  });
  const [scoreInput, setScoreInput] = useState<string>('0');
  const [newExam, setNewExam] = useState({
    name: '',
    category: 'REVIEW',
    score: 0,
    max_score: 100,
    grade: 'A',
    comment: '',
    is_unsubmitted: false,
    attendance: null as number | null,
  });

  useEffect(() => {
    if (id) {
      fetchStudentData(Number(id));
    }
  }, [id]);

  const calculateScore = (input: string, maxScore: number): number => {
    try {
      // 숫자, +, -, . 이외의 문자 제거 (1차 방어)
      const sanitized = input.replace(/[^0-9+\-.]/g, '');
      if (!sanitized) return 0;
      
      // 정규표현식을 이용해 숫자와 부호를 분리하여 안전하게 계산 (eval 대체)
      const tokens = sanitized.match(/[+\-]?[0-9.]+/g);
      if (!tokens) return 0;
      
      const result = tokens.reduce((acc, token) => acc + parseFloat(token), 0);
      
      if (isNaN(result)) return 0;
      
      // 부동소수점 오차 해결을 위해 소수점 둘째 자리까지 반올림
      const roundedResult = Math.round(result * 100) / 100;
      
      if (roundedResult < 0) {
        // 결과가 음수면 만점에서 차감
        return Math.max(0, Math.round((maxScore + roundedResult) * 100) / 100);
      }
      // 결과가 양수면 그대로 반환 (만점 초과 방지)
      return Math.min(maxScore, roundedResult);
    } catch (e) {
      return 0;
    }
  };

  const fetchStudentData = async (studentId: number) => {
    try {
      setLoading(true);
      setError('');

      const [
        studentData,
        attendanceData,
        examData,
        averageData,
        supplementaryData,
      ] = await Promise.all([
        studentAPI.getStudent(studentId),
        studentAPI.getAttendanceRecords(studentId),
        studentAPI.getExamRecords(studentId),
        examAPI.getExamAverages(studentId),
        studentAPI.getSupplementaryRecords(studentId),
      ]);

      setStudent(studentData);
      setAttendances(attendanceData);
      setExams(examData);
      setExamAverages(averageData);
      setSupplementaryRecords(supplementaryData);
    } catch (error) {

      setError('학생 정보를 불러오는 중 오류가 발생했습니다.');
    } finally {
      setLoading(false);
    }
  };

  const handleAttendanceSubmit = async () => {
    if (!student) return;

    if (!newAttendance.class_info) {
      setError('수업을 선택해주세요.');
      return;
    }

    // 유효성 검사
    if (newAttendance.homework_completion < 0 || newAttendance.homework_completion > 100) {
      setError('숙제 이행도는 0에서 100 사이여야 합니다.');
      return;
    }
    if (newAttendance.homework_accuracy < 0 || newAttendance.homework_accuracy > 100) {
      setError('숙제 정답률은 0에서 100 사이여야 합니다.');
      return;
    }

    try {
      setError('');
      await attendanceAPI.createAttendance({
        ...newAttendance,
        student: student.id,
        date: format(newAttendance.date, 'yyyy-MM-dd'),
        is_late: newAttendance.is_late === 'true',
      });

      setOpenAttendanceDialog(false);
      fetchStudentData(student.id);
      
      // 폼 초기화
      setNewAttendance({
        date: new Date(),
        class_type: 'REGULAR',
        content: '',
        is_late: 'false',
        homework_completion: 100,
        homework_accuracy: 100,
        class_info: null,
      });
    } catch (error: any) {
      setError(error.message || '출석 기록 추가 중 오류가 발생했습니다.');
    }
  };

  const handleExamSubmit = async (shouldOpenSupplementary: boolean = false) => {
    if (!student) return;

    const { category, name, max_score, grade, comment, is_unsubmitted, attendance } = newExam;
    const score = (category === 'REVIEW' || category === 'SCHOOL' || category === 'MOCK') 
      ? calculateScore(scoreInput, max_score)
      : 0;

    if (!attendance) {
      setError('출석 기록을 선택해주세요.');
      return;
    }

    let examData: any = { name, category, attendance, is_unsubmitted };

    if (is_unsubmitted) {
      if (category === 'REVIEW' || category === 'SCHOOL') {
        examData = { ...examData, score: 0, max_score };
      } else if (category === 'ESSAY' || category === 'ORAL') {
        examData = { ...examData, grade: 'F' };
      } else if (category === 'MOCK') {
        examData = { ...examData, score: 0, max_score };
      }
    } else {
      if (category === 'REVIEW' || category === 'SCHOOL') {
        if (score < 0 || score > max_score) {
          setError(`점수는 0에서 ${max_score} 사이여야 합니다.`);
          return;
        }
        examData = { ...examData, score, max_score };
      } else if (category === 'ESSAY' || category === 'ORAL') {
        examData = { ...examData, grade, comment };
      } else if (category === 'MOCK') {
        if (score < 0 || score > max_score) {
          setError(`점수는 0에서 ${max_score} 사이여야 합니다.`);
          return;
        }
        examData = { ...examData, score, max_score };
      }
    }

    try {
      setError('');
      await examAPI.createExam(examData);

      setOpenExamDialog(false);
      fetchStudentData(student.id);
      
      // 폼 초기화
      setNewExam({
        name: '',
        category: 'REVIEW',
        score: 0,
        max_score: 100,
        grade: 'A',
        comment: '',
        is_unsubmitted: false,
        attendance: null,
      });
      setScoreInput('0');

      if (shouldOpenSupplementary) {
        setOpenSupplementaryDialog(true);
      }
    } catch (error: any) {
      setError(error.message || '시험 기록 추가 중 오류가 발생했습니다.');
    }
  };

  const handleSupplementarySubmit = async () => {
    if (!student) return;
    if (!supplementaryData.date || !supplementaryData.hour || !supplementaryData.minute || !supplementaryData.content) {
      setSnackbar({ open: true, message: '모든 필드를 입력해주세요.', severity: 'error' });
      return;
    }

    const hour = supplementaryData.hour.padStart(2, '0');
    const minute = supplementaryData.minute.padStart(2, '0');
    const formattedDate = `${format(supplementaryData.date, 'MM월 dd일')} ${hour}시 ${minute}분`;

    try {
      await notificationAPI.sendSupplementaryNotification(
        student.id,
        formattedDate,
        supplementaryData.content
      );
      setSnackbar({ open: true, message: '보강 안내 알림톡이 전송되었습니다.', severity: 'success' });
      setOpenSupplementaryDialog(false);
      setSupplementaryData({
        date: new Date(),
        hour: '15',
        minute: '00',
        content: '',
      });
      // Refresh supplementary records
      const updatedRecords = await studentAPI.getSupplementaryRecords(student.id);
      setSupplementaryRecords(updatedRecords);
    } catch (error: any) {
      setSnackbar({ open: true, message: error.message || '전송 중 오류가 발생했습니다.', severity: 'error' });
    }
  };

  const handleAttendanceSelect = (attendanceId: number) => {
    setSelectedAttendances(prev => 
      prev.includes(attendanceId)
        ? prev.filter(id => id !== attendanceId)
        : [...prev, attendanceId]
    );
  };

  const handleExamSelect = (examId: number) => {
    setSelectedExams(prev => 
      prev.includes(examId)
        ? prev.filter(id => id !== examId)
        : [...prev, examId]
    );
  };

  const filteredAttendances = selectedClassId === 'all'
    ? attendances
    : attendances.filter(att => att.class_info === selectedClassId);

  const filteredExams = selectedClassId === 'all'
    ? exams
    : exams.filter(exam => exam.class_info === selectedClassId);

  const handleAttendanceSelectAll = () => {
    if (selectedAttendances.length === filteredAttendances.length) {
      setSelectedAttendances([]);
    } else {
      setSelectedAttendances(filteredAttendances.map(att => att.id));
    }
  };

  const handleExamSelectAll = () => {
    if (selectedExams.length === filteredExams.length) {
      setSelectedExams([]);
    } else {
      setSelectedExams(filteredExams.map(exam => exam.id));
    }
  };

  const handleDeleteAttendances = async () => {
    if (selectedAttendances.length === 0 || !student) return;

    try {
      setError('');
      const deletePromises = selectedAttendances.map(id =>
        attendanceAPI.deleteAttendance(id)
      );

      await Promise.all(deletePromises);
      setSelectedAttendances([]);
      setOpenDeleteAttendanceDialog(false);
      fetchStudentData(student.id);
    } catch (error: any) {
      setError(error.message || '출석 기록 삭제 중 오류가 발생했습니다.');
    }
  };

  const handleDeleteExams = async () => {
    if (selectedExams.length === 0 || !student) return;

    try {
      setError('');
      const deletePromises = selectedExams.map(id =>
        examAPI.deleteExam(id)
      );

      await Promise.all(deletePromises);
      setSelectedExams([]);
      setOpenDeleteExamDialog(false);
      fetchStudentData(student.id);
    } catch (error: any) {
      setError(error.message || '시험 기록 삭제 중 오류가 발생했습니다.');
    }
  };

  const handleDeleteAttendancesClick = () => {
    if (selectedAttendances.length === 0) return;
    setOpenDeleteAttendanceDialog(true);
  };

  const handleDeleteExamsClick = () => {
    if (selectedExams.length === 0) return;
    setOpenDeleteExamDialog(true);
  };

  const handleSendKakaoNotification = async () => {
    if (selectedAttendances.length === 0 || !student) {
      setSnackbar({
        open: true,
        message: '전송할 출석 기록을 선택해주세요.',
        severity: 'error',
      });
      return;
    }
  
    try {
      setError('');
      
      const promises = selectedAttendances.map(attendanceId => 
        notificationAPI.sendSingleNotification(student.id, attendanceId, useSubjectAverage)
      );
      
      const results = await Promise.allSettled(promises);
      
      const successfulSends = results.filter(result => result.status === 'fulfilled');
      const failedSends = results.filter(result => result.status === 'rejected');
  
      let message = '';
      if (successfulSends.length > 0) {
        const firstSuccess = (successfulSends[0] as PromiseFulfilledResult<any>).value;
        const studentName = firstSuccess.data.student.name;
        const count = successfulSends.length;
        message += `${studentName} 학생의 알림톡 ${count}건 전송에 성공했습니다. `;
      }
      if (failedSends.length > 0) {
        const errorMessages = failedSends.map(f => (f as PromiseRejectedResult).reason.message);
        if (failedSends.length === 1) {
          message += `전송 실패: ${errorMessages[0]}`;
        } else {
          const uniqueErrors = Array.from(new Set(errorMessages));
          message += `${failedSends.length}건의 전송에 실패했습니다. (${uniqueErrors.join(', ')})`;
        }
      }
  
      setSnackbar({
        open: true,
        message: message || '알림톡 전송이 완료되었습니다.',
        severity: failedSends.length > 0 ? 'error' : 'success',
      });
  
      setOpenSendDialog(false);
      setUseSubjectAverage(false);
      setSelectedAttendances([]);
      fetchStudentData(student.id);
  
    } catch (error: any) {
      setSnackbar({
        open: true,
        message: error.message || '알림톡 전송 중 오류가 발생했습니다.',
        severity: 'error',
      });
    }
  };

  const loadSendTargetData = async () => {
    if (selectedAttendances.length === 0 || !student) return;

    try {
      setLoadingSendData(true);
      setError('');
      
      const promises = selectedAttendances.map(attendanceId => 
        notificationAPI.sendSingleNotification(student.id, attendanceId, useSubjectAverage, true)
      );
      
      const results = await Promise.all(promises);
      setSendTargets(results);
      setOpenSendDialog(true);
    } catch (error: any) {
      const errorMessage = error.message || '전송 데이터를 불러오는 중 오류가 발생했습니다.';
      setSnackbar({ open: true, message: errorMessage, severity: 'error' });
    } finally {
      setLoadingSendData(false);
    }
  };

  useEffect(() => {
    if (openSendDialog) {
      loadSendTargetData();
    }
  }, [useSubjectAverage]);

  const handleSendButtonClick = () => {
    if (selectedAttendances.length === 0) {
      setSnackbar({
        open: true,
        message: '전송할 출석 기록을 선택해주세요.',
        severity: 'error',
      });
      return;
    }
    loadSendTargetData();
  };

  const handleSnackbarClose = () => {
    setSnackbar(prev => ({ ...prev, open: false }));
  };

  if (loading) {
    return <Typography>학생 정보를 불러오는 중...</Typography>;
  }

  if (!student) {
    return (
      <Container maxWidth="lg" sx={{ mt: 4 }}>
        {error ? (
          <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>
        ) : (
          <Typography>학생을 찾을 수 없습니다.</Typography>
        )}
        <Button variant="outlined" onClick={() => navigate('/students')}>
          목록으로 돌아가기
        </Button>
      </Container>
    );
  }

  return (
    <Container maxWidth="lg" sx={{ mt: 4, mb: 4 }}>
      <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 3 }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
          {filteredStudentIds.length > 0 && (
            <Tooltip title="이전 학생">
              <span>
                <IconButton 
                  onClick={() => handleNavigateToStudent(prevStudentId!)} 
                  disabled={!hasPrev} 
                  color="primary"
                >
                  <ChevronLeftIcon />
                </IconButton>
              </span>
            </Tooltip>
          )}
          <Typography variant="h4">
            {student.name} {student.school ? `(${student.school})` : ''} 학생 관리
          </Typography>
          {filteredStudentIds.length > 0 && (
            <Tooltip title="다음 학생">
              <span>
                <IconButton 
                  onClick={() => handleNavigateToStudent(nextStudentId!)} 
                  disabled={!hasNext} 
                  color="primary"
                >
                  <ChevronRightIcon />
                </IconButton>
              </span>
            </Tooltip>
          )}
        </Box>
        <Box sx={{ display: 'flex', gap: 2 }}>
          <Button
            variant="contained"
            color="primary"
            startIcon={<SendIcon />}
            onClick={handleSendButtonClick}
            disabled={selectedAttendances.length === 0}
          >
            전송하기
          </Button>
          <Button
            variant="contained"
            color="secondary"
            startIcon={<EventNoteIcon />}
            onClick={() => setOpenSupplementaryDialog(true)}
          >
            보강 안내 전송
          </Button>
          <Button variant="outlined" onClick={() => navigate('/students')}>
            목록으로 돌아가기
          </Button>
        </Box>
      </Box>

      {/* 보강 안내 다이얼로그 */}
      <Dialog open={openSupplementaryDialog} onClose={() => setOpenSupplementaryDialog(false)} maxWidth="sm" fullWidth>
        <DialogTitle>보강 안내 알림톡 전송</DialogTitle>
        <DialogContent>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 3, mt: 1 }}>
            학생과 학부모님께 보강 일정을 안내하는 알림톡을 전송합니다.
          </Typography>
          
          <Box sx={{ mb: 2 }}>
            <LocalizationProvider dateAdapter={AdapterDateFns}>
              <DatePicker
                label="보강 날짜"
                value={supplementaryData.date}
                onChange={(date) => setSupplementaryData({ ...supplementaryData, date: date || new Date() })}
                sx={{ width: '100%', mb: 2 }}
              />
            </LocalizationProvider>
          </Box>

          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 2 }}>
            <TextField
              label="시"
              type="number"
              value={supplementaryData.hour}
              onChange={(e) => setSupplementaryData({ ...supplementaryData, hour: e.target.value })}
              inputProps={{ min: 0, max: 23 }}
              sx={{ width: '80px' }}
            />
            <Typography>시</Typography>
            <TextField
              label="분"
              type="number"
              value={supplementaryData.minute}
              onChange={(e) => setSupplementaryData({ ...supplementaryData, minute: e.target.value })}
              inputProps={{ min: 0, max: 59, step: 5 }}
              sx={{ width: '80px' }}
            />
            <Typography>분</Typography>
            <Typography variant="caption" color="text.secondary" sx={{ ml: 1 }}>
              (24시간 형식)
            </Typography>
          </Box>

          <TextField
            fullWidth
            multiline
            rows={4}
            label="보강 세부 내용"
            placeholder="예: 1단원 내용 보충 및 재시험"
            value={supplementaryData.content}
            onChange={(e) => setSupplementaryData({ ...supplementaryData, content: e.target.value })}
            sx={{ mb: 2 }}
          />
          
          <Divider sx={{ my: 2 }} />
          
          <Typography variant="subtitle2" sx={{ mb: 1 }}>전송 메시지 미리보기:</Typography>
          <Box sx={{ p: 2, bgcolor: '#f5f5f5', borderRadius: 1, whiteSpace: 'pre-wrap', fontSize: '0.875rem' }}>
            {`${student?.name} 학생 보강 수업 안내

■ 보강 일시: ${format(supplementaryData.date, 'MM월 dd일')} ${supplementaryData.hour}시 ${supplementaryData.minute}분

■ 보강 내용:
${supplementaryData.content || '(내용 입력)'}

늦지 않게 보내주세요`}
          </Box>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setOpenSupplementaryDialog(false)}>취소</Button>
          <Button onClick={handleSupplementarySubmit} variant="contained" color="secondary">
            전송하기
          </Button>
        </DialogActions>
      </Dialog>

      <Paper sx={{ p: 2, mb: 3 }}>
        <FormControl>
          <InputLabel>반 선택</InputLabel>
          <Select
            value={selectedClassId}
            label="반 선택"
            onChange={(e) => setSelectedClassId(e.target.value as number | 'all')}
            sx={{ minWidth: 200 }}
          >
            <MenuItem value="all">전체</MenuItem>
            {student.classes.map((classInfo) => (
              <MenuItem key={classInfo.id} value={classInfo.id}>
                {classInfo.name}
              </MenuItem>
            ))}
          </Select>
        </FormControl>
      </Paper>

      <Alert severity="info" sx={{ mb: 3 }}>
        <Box component="span" sx={{ display: 'block', mb: 0.5 }}>
          ※ <strong>출석 기록</strong>을 체크해야 상단의 [전송하기] 버튼이 활성화됩니다.
        </Box>
        <Box component="span" sx={{ display: 'block' }}>
          ※ 시험 기록 전송 시 <strong>시험 종류</strong>(복습테스트, 모의고사 등)는 알림톡 내용에 포함되지 않습니다.
        </Box>
      </Alert>

      <Box sx={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
        <Box>
          <Paper sx={{ p: 2 }}>
            <Box sx={{ display: 'flex', justifyContent: 'space-between', mb: 2 }}>
              <Typography variant="h6">
                출석 기록
              </Typography>
              <Box sx={{ display: 'flex', gap: 1 }}>
                {selectedAttendances.length > 0 && (
                  <Button
                    variant="outlined"
                    color="error"
                    startIcon={<DeleteIcon />}
                    onClick={handleDeleteAttendancesClick}
                  >
                    선택 삭제 ({selectedAttendances.length})
                  </Button>
                )}
                <Button
                  variant="contained"
                  onClick={() => {
                    setNewAttendance({
                      ...newAttendance,
                      is_late: 'false',
                      date: new Date()
                    });
                    setOpenAttendanceDialog(true);
                  }}
                >
                  출석 기록 추가
                </Button>
              </Box>
            </Box>
            <TableContainer sx={{ maxHeight: 800 }}>
              <Table stickyHeader>
                <TableHead>
                  <TableRow>
                    <TableCell padding="checkbox">
                      <Checkbox
                        checked={filteredAttendances.length > 0 && selectedAttendances.length === filteredAttendances.length}
                        indeterminate={selectedAttendances.length > 0 && selectedAttendances.length < filteredAttendances.length}
                        onChange={handleAttendanceSelectAll}
                      />
                    </TableCell>
                    <TableCell>날짜</TableCell>
                    <TableCell>수업 종류</TableCell>
                    <TableCell>내용</TableCell>
                    <TableCell>지각</TableCell>
                    <TableCell>숙제 이행도</TableCell>
                    <TableCell>숙제 정답률</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {filteredAttendances.map((attendance) => (
                    <TableRow key={attendance.id}>
                      <TableCell padding="checkbox">
                        <Checkbox
                          checked={selectedAttendances.includes(attendance.id)}
                          onChange={() => handleAttendanceSelect(attendance.id)}
                        />
                      </TableCell>
                      <TableCell>{attendance.date}</TableCell>
                      <TableCell>{attendance.class_type_display}</TableCell>
                      <TableCell>{attendance.content}</TableCell>
                      <TableCell>{attendance.is_late ? '예' : '아니오'}</TableCell>
                      <TableCell>{attendance.homework_completion}%</TableCell>
                      <TableCell>{attendance.homework_accuracy}%</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TableContainer>
          </Paper>
        </Box>

        <Box>
          <Paper sx={{ p: 2 }}>
            <Box sx={{ display: 'flex', justifyContent: 'space-between', mb: 2 }}>
              <Typography variant="h6">
                시험 기록
              </Typography>
              <Box sx={{ display: 'flex', gap: 1 }}>
                {selectedExams.length > 0 && (
                  <Button
                    variant="outlined"
                    color="error"
                    startIcon={<DeleteIcon />}
                    onClick={handleDeleteExamsClick}
                  >
                    선택 삭제 ({selectedExams.length})
                  </Button>
                )}
                <Button
                  variant="contained"
                  onClick={() => {
                    setNewExam({ // Reset the whole form
                        name: '',
                        category: 'REVIEW',
                        score: 0,
                        max_score: 100,
                        grade: 'A',
                        comment: '',
                        is_unsubmitted: false,
                        attendance: attendances.length > 0 ? attendances[0].id : null
                    });
                    setOpenExamDialog(true);
                  }}
                >
                  시험 기록 추가
                </Button>
              </Box>
            </Box>
            <TableContainer sx={{ maxHeight: 800 }}>
              <Table stickyHeader>
                <TableHead>
                  <TableRow>
                    <TableCell padding="checkbox">
                      <Checkbox
                        checked={filteredExams.length > 0 && selectedExams.length === filteredExams.length}
                        indeterminate={selectedExams.length > 0 && selectedExams.length < filteredExams.length}
                        onChange={handleExamSelectAll}
                      />
                    </TableCell>
                    <TableCell>시험 이름</TableCell>
                    <TableCell>시험 종류</TableCell>
                    <TableCell>결과</TableCell>
                    <TableCell>시험 날짜</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {filteredExams.map((exam) => (
                    <TableRow key={exam.id}>
                      <TableCell padding="checkbox">
                        <Checkbox
                          checked={selectedExams.includes(exam.id)}
                          onChange={() => handleExamSelect(exam.id)}
                        />
                      </TableCell>
                      <TableCell>{exam.name}</TableCell>
                      <TableCell>{exam.category_display}</TableCell>
                      <TableCell sx={{ maxWidth: 250 }}>
                        {exam.is_unsubmitted 
                          ? <Chip label="미제출" size="small" color="error" variant="outlined" />
                          : (exam.grade ? exam.grade : `${exam.score}/${exam.max_score}`)}
                        {exam.comment && !exam.is_unsubmitted && (
                          <Typography 
                            variant="caption" 
                            display="block" 
                            color="text.secondary"
                            sx={{ 
                              whiteSpace: 'normal', 
                              wordBreak: 'break-word',
                              mt: 0.5,
                              lineHeight: 1.2
                            }}
                          >
                            {exam.comment}
                          </Typography>
                        )}
                      </TableCell>
                      <TableCell>{exam.exam_date}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TableContainer>
          </Paper>
        </Box>

        <Box>
          <Paper sx={{ p: 2 }}>
            <Box sx={{ display: 'flex', justifyContent: 'space-between', mb: 2 }}>
              <Typography variant="h6">
                보강 안내 기록
              </Typography>
            </Box>
            <TableContainer sx={{ maxHeight: 600 }}>
              <Table stickyHeader>
                <TableHead>
                  <TableRow>
                    <TableCell>보강 일시</TableCell>
                    <TableCell>보강 내용</TableCell>
                    <TableCell>발송 일시</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {supplementaryRecords.length > 0 ? (
                    supplementaryRecords.map((record) => (
                      <TableRow key={record.id}>
                        <TableCell sx={{ fontWeight: 'bold', whiteSpace: 'nowrap' }}>
                          {record.date_info}
                        </TableCell>
                        <TableCell sx={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>
                          {record.content}
                        </TableCell>
                        <TableCell sx={{ color: 'text.secondary', fontSize: '0.8rem', whiteSpace: 'nowrap' }}>
                          {format(new Date(record.created_at), 'yyyy-MM-dd HH:mm')}
                        </TableCell>
                      </TableRow>
                    ))
                  ) : (
                    <TableRow>
                      <TableCell colSpan={3} align="center" sx={{ py: 3, color: 'text.secondary' }}>
                        보강 안내 기록이 없습니다.
                      </TableCell>
                    </TableRow>
                  )}
                </TableBody>
              </Table>
            </TableContainer>
          </Paper>
        </Box>
      </Box>

      {/* 출석 기록 추가 다이얼로그 */}
      <Dialog open={openAttendanceDialog} onClose={() => setOpenAttendanceDialog(false)}>
        <DialogTitle>출석 기록 추가</DialogTitle>
        <DialogContent>
          {error && <Alert severity="error" sx={{ mt: 2, mb: 1 }}>{error}</Alert>}
          <FormControl fullWidth sx={{ mt: 2, mb: 2 }}>
            <InputLabel>수업 선택</InputLabel>
            <Select
                value={newAttendance.class_info || ''}
                label="수업 선택"
                onChange={(e) => setNewAttendance({ ...newAttendance, class_info: e.target.value as number })}
            >
                {student?.classes.map(classInfo => (
                    <MenuItem key={classInfo.id} value={classInfo.id}>{classInfo.name}</MenuItem>
                ))}
            </Select>
          </FormControl>
          <LocalizationProvider dateAdapter={AdapterDateFns}>
            <DatePicker
              label="날짜"
              value={newAttendance.date}
              onChange={(date) => setNewAttendance({ ...newAttendance, date: date || new Date() })}
              sx={{ mb: 2, width: '100%' }}
            />
          </LocalizationProvider>
          <FormControl fullWidth sx={{ mb: 2 }}>
            <InputLabel id="class-type-label">수업 종류</InputLabel>
            <Select
              labelId="class-type-label"
              value={newAttendance.class_type}
              label="수업 종류"
              onChange={(e) => setNewAttendance({ ...newAttendance, class_type: e.target.value })}
            >
              <MenuItem value="REGULAR">정규</MenuItem>
              <MenuItem value="MAKEUP">대체</MenuItem>
              <MenuItem value="EXTRA">보강</MenuItem>
              <MenuItem value="ADDITIONAL">추가</MenuItem>
            </Select>
          </FormControl>
          <TextField
            fullWidth
            multiline
            rows={4}
            label="수업 내용"
            value={newAttendance.content}
            onChange={(e) => setNewAttendance({ ...newAttendance, content: e.target.value })}
            sx={{ mb: 2 }}
          />
          <FormControl fullWidth sx={{ mb: 2 }}>
            <InputLabel id="is-late-label">지각 여부</InputLabel>
            <Select
              labelId="is-late-label"
              value={newAttendance.is_late}
              label="지각 여부"
              onChange={(e) => setNewAttendance({ ...newAttendance, is_late: e.target.value })}
            >
              <MenuItem value="false">아니오</MenuItem>
              <MenuItem value="true">예</MenuItem>
            </Select>
          </FormControl>
          
          <Typography gutterBottom>
            숙제 이행도: {newAttendance.homework_completion}%
          </Typography>
          <Slider
            value={newAttendance.homework_completion}
            onChange={(_, value) => setNewAttendance({ ...newAttendance, homework_completion: value as number })}
            min={0}
            max={100}
            step={1}
            marks={[
              { value: 0, label: '0%' },
              { value: 50, label: '50%' },
              { value: 100, label: '100%' },
            ]}
            sx={{ mb: 2 }}
          />
          
          <Typography gutterBottom>
            숙제 정답률: {newAttendance.homework_accuracy}%
          </Typography>
          <Slider
            value={newAttendance.homework_accuracy}
            onChange={(_, value) => setNewAttendance({ ...newAttendance, homework_accuracy: value as number })}
            min={0}
            max={100}
            step={1}
            marks={[
              { value: 0, label: '0%' },
              { value: 50, label: '50%' },
              { value: 100, label: '100%' },
            ]}
          />
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setOpenAttendanceDialog(false)}>취소</Button>
          <Button onClick={handleAttendanceSubmit} variant="contained">
            저장
          </Button>
        </DialogActions>
      </Dialog>

      {/* 시험 기록 추가 다이얼로그 */}
      <Dialog open={openExamDialog} onClose={() => setOpenExamDialog(false)} sx={{ '& .MuiDialog-paper': { width: '500px' } }}>
        <DialogTitle>시험 기록 추가</DialogTitle>
        <DialogContent>
          {error && <Alert severity="error" sx={{ mt: 2, mb: 1 }}>{error}</Alert>}
          <FormControl fullWidth sx={{ mt: 2, mb: 2 }}>
            <InputLabel id="exam-category-label">시험 종류</InputLabel>
            <Select
              labelId="exam-category-label"
              value={newExam.category}
              label="시험 종류"
              onChange={(e) => setNewExam({ ...newExam, category: e.target.value, score: 0, max_score: e.target.value === 'MOCK' ? 50 : 100 })}
            >
              <MenuItem value="REVIEW">복습테스트</MenuItem>
              <MenuItem value="ESSAY">서술테스트</MenuItem>
              <MenuItem value="ORAL">구술테스트</MenuItem>
              <MenuItem value="MOCK">모의고사</MenuItem>
              <MenuItem value="SCHOOL">학교기출</MenuItem>
            </Select>
          </FormControl>
          <TextField
            fullWidth
            label="시험 이름"
            value={newExam.name}
            onChange={(e) => setNewExam({ ...newExam, name: e.target.value })}
            sx={{ mb: 2 }}
          />

          <FormControlLabel
            control={
              <Checkbox
                checked={newExam.is_unsubmitted}
                onChange={(e) => setNewExam({ ...newExam, is_unsubmitted: e.target.checked })}
                color="error"
                size="small"
              />
            }
            label={<Typography variant="body2">미제출 체크</Typography>}
            sx={{ mb: 1 }}
          />

          {(newExam.category === 'REVIEW' || newExam.category === 'SCHOOL') && (
            <>
              <TextField
                fullWidth
                type="number"
                label="만점"
                value={newExam.max_score}
                onChange={(e) => {
                  const value = Number(e.target.value);
                  if (value > 0) {
                    setNewExam({ ...newExam, max_score: value });
                  }
                }}
                inputProps={{ min: 1, step: 'any' }}
                sx={{ mb: 2 }}
              />
              {!newExam.is_unsubmitted && (
                <TextField
                  fullWidth
                  label="점수"
                  value={scoreInput}
                  onChange={(e) => setScoreInput(e.target.value)}
                  onBlur={() => setScoreInput(calculateScore(scoreInput, newExam.max_score).toString())}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      setScoreInput(calculateScore(scoreInput, newExam.max_score).toString());
                    }
                  }}
                  sx={{ mb: 1 }}
                  helperText="수식 입력 가능 (예: 80+5, 100-10, -5). 음수 입력 시 만점에서 차감됩니다."
                />
              )}
            </>
          )}

          {newExam.category === 'MOCK' && (
            <>
              <TextField
                fullWidth
                type="number"
                label="만점"
                value={newExam.max_score}
                onChange={(e) => {
                  const value = Number(e.target.value);
                  if (value > 0) {
                    setNewExam({ ...newExam, max_score: value });
                  }
                }}
                inputProps={{ min: 1, step: 'any' }}
                sx={{ mb: 2 }}
              />
              {!newExam.is_unsubmitted && (
                <TextField
                  fullWidth
                  label="점수"
                  value={scoreInput}
                  onChange={(e) => setScoreInput(e.target.value)}
                  onBlur={() => setScoreInput(calculateScore(scoreInput, newExam.max_score).toString())}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      setScoreInput(calculateScore(scoreInput, newExam.max_score).toString());
                    }
                  }}
                  sx={{ mb: 1 }}
                  helperText="수식 입력 가능 (예: 40+5, 50-10, -5). 음수 입력 시 만점에서 차감됩니다."
                />
              )}
            </>
          )}

          {(newExam.category === 'ESSAY' || newExam.category === 'ORAL') && !newExam.is_unsubmitted && (
            <>
              <FormControl fullWidth sx={{ mb: 2 }}>
                <InputLabel id="exam-grade-label">등급</InputLabel>
                <Select
                  labelId="exam-grade-label"
                  value={newExam.grade}
                  label="등급"
                  onChange={(e) => setNewExam({ ...newExam, grade: e.target.value })}
                >
                  <MenuItem value="A+">A+</MenuItem>
                  <MenuItem value="A">A</MenuItem>
                  <MenuItem value="A-">A-</MenuItem>
                  <MenuItem value="B+">B+</MenuItem>
                  <MenuItem value="B">B</MenuItem>
                  <MenuItem value="B-">B-</MenuItem>
                  <MenuItem value="C+">C+</MenuItem>
                  <MenuItem value="C">C</MenuItem>
                  <MenuItem value="C-">C-</MenuItem>
                  <MenuItem value="D">D</MenuItem>
                  <MenuItem value="F">F</MenuItem>
                </Select>
              </FormControl>
              <TextField
                fullWidth
                multiline
                rows={3}
                label="코멘트"
                value={newExam.comment}
                onChange={(e) => setNewExam({ ...newExam, comment: e.target.value })}
                sx={{ mb: 2 }}
                placeholder="시험에 대한 코멘트를 입력하세요"
              />
            </>
          )}
          
          <FormControl fullWidth>
            <InputLabel id="attendance-label">출석 기록 선택</InputLabel>
            <Select
              labelId="attendance-label"
              value={newExam.attendance || ''}
              label="출석 기록 선택"
              onChange={(e) => setNewExam({ ...newExam, attendance: e.target.value as number })}
              MenuProps={{
                PaperProps: {
                  style: {
                    maxHeight: 300,
                  },
                },
              }}
            >
              {attendances.map((attendance) => (
                <MenuItem key={attendance.id} value={attendance.id}>
                  {attendance.date} - {attendance.class_info_name || '알 수 없는 반'}
                </MenuItem>
              ))}
            </Select>
          </FormControl>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setOpenExamDialog(false)}>취소</Button>
          {newExam.is_unsubmitted && (
            <Button onClick={() => handleExamSubmit(true)} variant="contained" color="secondary">
              저장 및 보강 안내
            </Button>
          )}
          <Button onClick={() => handleExamSubmit(false)} variant="contained" color="primary">
            저장
          </Button>
        </DialogActions>
      </Dialog>

      {/* 출석 기록 삭제 확인 다이얼로그 */}
      <Dialog 
        open={openDeleteAttendanceDialog} 
        onClose={() => setOpenDeleteAttendanceDialog(false)}
        maxWidth="sm"
        fullWidth
      >
        <DialogTitle>출석 기록 삭제 확인</DialogTitle>
        <DialogContent>
          <Alert severity="warning" sx={{ mb: 2 }}>
            이 작업은 되돌릴 수 없습니다.
          </Alert>
          <Typography>
            선택된 <strong>{selectedAttendances.length}개</strong>의 출석 기록을 삭제하시겠습니까?
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
            출석 기록과 함께 연관된 시험 기록도 함께 삭제됩니다.
          </Typography>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setOpenDeleteAttendanceDialog(false)} variant="outlined">
            취소
          </Button>
          <Button onClick={handleDeleteAttendances} color="error" variant="contained">
            삭제
          </Button>
        </DialogActions>
      </Dialog>

      {/* 시험 기록 삭제 확인 다이얼로그 */}
      <Dialog 
        open={openDeleteExamDialog} 
        onClose={() => setOpenDeleteExamDialog(false)}
        maxWidth="sm"
        fullWidth
      >
        <DialogTitle>시험 기록 삭제 확인</DialogTitle>
        <DialogContent>
          <Alert severity="warning" sx={{ mb: 2 }}>
            이 작업은 되돌릴 수 없습니다.
          </Alert>
          <Typography>
            선택된 <strong>{selectedExams.length}개</strong>의 시험 기록을 삭제하시겠습니까?
          </Typography>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setOpenDeleteExamDialog(false)} variant="outlined">
            취소
          </Button>
          <Button onClick={handleDeleteExams} color="error" variant="contained">
            삭제
          </Button>
        </DialogActions>
      </Dialog>

      {/* 전송 확인 다이얼로그 */}
      <Dialog 
        open={openSendDialog} 
        onClose={() => { setOpenSendDialog(false); setUseSubjectAverage(false); }}
        maxWidth="lg"
        fullWidth
      >
        <DialogTitle>카카오톡 알림톡 전송 확인</DialogTitle>
        <DialogContent>
          {loadingSendData && sendTargets.length === 0 ? (
            <Box sx={{ display: 'flex', justifyContent: 'center', py: 5 }}>
              <CircularProgress />
            </Box>
          ) : (
            sendTargets.length > 0 && student && (
              <>
                <Alert severity="info" sx={{ mb: 2 }}>
                  선택된 <strong>{selectedAttendances.length}개</strong>의 출석 기록을 학부모님께 전송합니다. (시험 종류는 전송 내용에 포함되지 않습니다)
                </Alert>
                
                <Typography variant="h6" sx={{ mb: 1 }}>
                  전송 대상
                </Typography>
                <Typography sx={{ mb: 2 }}>
                  학생: <strong>{student.name}</strong><br />
                  학부모 연락처: <strong>{student.parent_phone}</strong><br />
                </Typography>

                <Box sx={{ mb: 2, display: 'flex', alignItems: 'center' }}>
                  <FormControlLabel
                    control={
                      <Checkbox
                        checked={useSubjectAverage}
                        onChange={(e) => setUseSubjectAverage(e.target.checked)}
                        color="primary"
                        disabled={loading || loadingSendData}
                      />
                    }
                    label={<Typography variant="body2">동일 과목 전체 반 평균으로 전송 (체크하지 않으면 동일 반 평균으로 계산됩니다)</Typography>}
                  />
                </Box>

                <Divider sx={{ my: 2 }} />

                <Typography variant="h6" sx={{ mb: 2 }}>
                  전송할 내용 미리보기
                </Typography>
                
                <Box sx={{ maxHeight: 500, overflow: 'auto', mb: 2 }}>
                  {sendTargets.map((target, index) => {
                    const selectedAttendance = target.attendance;
                    const relatedExams = target.exams;

                    return (
                      <Box key={index} sx={{ mb: 3, p: 2, border: '1px solid #e0e0e0', borderRadius: 1 }}>
                        <Typography variant="h6" sx={{ mb: 1, color: 'primary.main' }}>
                          {index + 1}. {selectedAttendance.date} - {selectedAttendance.class_type_display}
                        </Typography>
                        
                        <Divider sx={{ my: 1 }} />

                        <Typography variant="subtitle1" sx={{ mb: 1, fontWeight: 'bold' }}>
                          출석 기록
                        </Typography>
                        <Box sx={{ pl: 1, mb: 2 }}>
                          <Typography variant="body2">
                            날짜: <strong>{selectedAttendance.date}</strong><br />
                            수업 종류: <strong>{selectedAttendance.class_type_display}</strong><br />
                            내용: <strong>{selectedAttendance.content || '내용 없음'}</strong><br />
                            지각: <strong>{selectedAttendance.is_late ? '예' : '아니오'}</strong><br />
                            숙제 이행도: <strong>{selectedAttendance.homework_completion}%</strong><br />
                            숙제 정답률: <strong>{selectedAttendance.homework_accuracy}%</strong>
                          </Typography>
                        </Box>

                        {relatedExams.length > 0 && (
                          <>
                            <Divider sx={{ my: 1 }} />
                            <Typography variant="subtitle1" sx={{ mb: 1, fontWeight: 'bold', color: 'primary.main' }}>
                              테스트 상세 결과 ({relatedExams.length}개)
                            </Typography>
                            <Box sx={{ pl: 1 }}>
                              {relatedExams.map((exam: any, examIndex: number) => {
                                return (
                                  <Box key={examIndex} sx={{ mb: 1, p: 1, backgroundColor: '#f9f9f9', borderRadius: 1, border: '1px solid #eee' }}>
                                    <Typography variant="body2">
                                      <strong>- {exam.name} ({exam.category_display})</strong>:{' '}
                                      {exam.is_unsubmitted
                                        ? '미제출'
                                        : (exam.grade ? `${exam.grade} 등급` : `${exam.score}/${exam.max_score}점`)}
                                      {exam.class_average && !exam.grade && !exam.is_unsubmitted && (
                                        <Typography component="span" variant="caption" color="text.secondary" sx={{ ml: 1 }}>
                                          ({useSubjectAverage ? '전체' : '반'} 평균: {Math.round(exam.class_average * 10) / 10}점 / 최고: {exam.class_max_score}점)
                                        </Typography>
                                      )}
                                    </Typography>
                                    {exam.comment && (
                                      <Typography variant="caption" display="block" sx={{ mt: 0.5, color: 'text.secondary', fontStyle: 'italic' }}>
                                        (코멘트: {exam.comment})
                                      </Typography>
                                    )}
                                  </Box>
                                );
                              })}
                            </Box>
                          </>
                        )}

                        {relatedExams.length === 0 && (
                          <>
                            <Divider sx={{ my: 1 }} />
                            <Typography variant="body2" color="text.secondary">
                              관련된 시험 기록이 없습니다.
                            </Typography>
                          </>
                        )}
                      </Box>
                    );
                  })}
                </Box>

                <Alert severity="warning" sx={{ mt: 2 }}>
                  위 내용이 학부모님께 전송됩니다. 신중하게 확인 후 전송해주세요.
                </Alert>
              </>
            )
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => { setOpenSendDialog(false); setUseSubjectAverage(false); }} variant="outlined" disabled={loading}>
            취소
          </Button>
          <Button 
            onClick={handleSendKakaoNotification} 
            color="primary" 
            variant="contained"
            disabled={loading || loadingSendData}
          >
            {loading ? '전송 중...' : '전송'}
          </Button>
        </DialogActions>
      </Dialog>

      {/* 스낵바 */}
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

export default StudentManagement; 