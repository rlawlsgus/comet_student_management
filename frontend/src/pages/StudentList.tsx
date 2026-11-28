import React, { useState, useEffect } from 'react';
import {
  Container,
  Paper,
  Typography,
  Button,
  Box,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  IconButton,
  FormControl,
  InputLabel,
  Select,
  MenuItem,
  SelectChangeEvent,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogContentText,
  DialogActions,
  Alert,
  Tooltip,
  Snackbar,
  Divider,
  Slider,
  TextField,
  Chip,
  Checkbox,
  FormControlLabel,
  FormHelperText,
  CircularProgress,
  ToggleButton,
  ToggleButtonGroup,
} from '@mui/material';
import EditIcon from '@mui/icons-material/Edit';
import DeleteIcon from '@mui/icons-material/Delete';
import NoteIcon from '@mui/icons-material/AutoStories';
import SendIcon from '@mui/icons-material/Send';
import AssignmentIcon from '@mui/icons-material/Assignment';
import SchoolIcon from '@mui/icons-material/School';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../contexts/AuthContext';
import { studentAPI, classAPI, attendanceAPI, examAPI, notificationAPI, subjectAPI, isAlreadySent, fingerprintsOf } from '../services/api';
import MessagePreview from '../components/MessagePreview';
import StudentImportDialog from '../components/StudentImportDialog';
import BulkRecordDialog from '../components/BulkRecordDialog';
import AlreadySentChip from '../components/AlreadySentChip';
import { DatePicker } from '@mui/x-date-pickers/DatePicker';
import { LocalizationProvider } from '@mui/x-date-pickers/LocalizationProvider';
import { AdapterDateFns } from '@mui/x-date-pickers/AdapterDateFns';
import { format } from 'date-fns';
import { BUSINESS_DAY_START_HOUR, businessDate, businessDateString } from '../utils/dateUtils';

interface Subject {
  id: number;
  name: string;
}

interface Student {
  id: number;
  name: string;
  classes: number[];
  parent_phone: string;
  student_phone?: string;
  school?: string;
  attendance_stats: {
    total_classes: number;
    attended_classes: number;
    late_count: number;
  };
  exam_stats: {
    average_score: number;
    highest_score: number;
    lowest_score: number;
  };
}

interface Class {
  id: number;
  name: string;
  subject: number;
  subject_detail?: { id: number; name: string };
}

interface StudentListFilters {
  subject: string;
  classId: string;
  name: string;
}

const StudentList: React.FC = () => {
  const navigate = useNavigate();
  const { user } = useAuth();
  const [students, setStudents] = useState<Student[]>([]);
  const [classes, setClasses] = useState<Class[]>([]);
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [loading, setLoading] = useState(true);
  const [deleteDialogOpen, setDeleteDialogOpen] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<{ id: number; name: string } | null>(null);
  const [openAttendanceDialog, setOpenAttendanceDialog] = useState(false);
  const [openExamDialog, setOpenExamDialog] = useState(false);
  const [openSendDialog, setOpenSendDialog] = useState(false);
  const [openImportDialog, setOpenImportDialog] = useState(false);
  const [openBulkRecordDialog, setOpenBulkRecordDialog] = useState(false);
  // 같은 내용으로 이미 보낸 학생에게도 다시 보낼지
  const [resendDuplicates, setResendDuplicates] = useState(false);
  const [useSubjectAverage, setUseSubjectAverage] = useState<boolean>(false);
  // 알림톡 일괄 전송: 어느 날짜 수업을 보낼지 (기본: 새벽 4시 전이면 전날)
  const [sendDate, setSendDate] = useState<string>(() => businessDateString());
  const [openResultDialog, setOpenResultDialog] = useState(false);
  const [sendResult, setSendResult] = useState<{ total: number; success: number; failed: any[] }>({ total: 0, success: 0, failed: [] });
  const [selectedStudent, setSelectedStudent] = useState<Student | null>(null);
  const [studentAttendances, setStudentAttendances] = useState<any[]>([]);
  const [error, setError] = useState<string>('');
  const [snackbar, setSnackbar] = useState<{ open: boolean; message: string; severity: 'success' | 'error' | 'info' | 'warning' }>({
    open: false,
    message: '',
    severity: 'success',
  });

  const [filters, setFilters] = useState<StudentListFilters>(() => {
    const savedFilters = sessionStorage.getItem('studentListFilters');
    return savedFilters ? JSON.parse(savedFilters) : {
      subject: '',
      classId: '',
      name: '',
    };
  });

  const [newAttendance, setNewAttendance] = useState({
    date: businessDate(),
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
    fetchData();
  }, []);

  useEffect(() => {
    sessionStorage.setItem('studentListFilters', JSON.stringify(filters));
  }, [filters]);

  // 전송 창이 열린 상태에서 평균 기준이나 날짜를 바꾸면 미리보기를 다시 불러온다
  useEffect(() => {
    if (openSendDialog) {
      loadSendTargetData();
    }
  }, [useSubjectAverage, sendDate]);

  const fetchData = async () => {
    try {
      const [studentsResponse, classesResponse, subjectsResponse] = await Promise.all([
        studentAPI.getStudents(),
        classAPI.getClasses(),
        subjectAPI.getSubjects()
      ]);
      setStudents(studentsResponse);
      setClasses(classesResponse);
      setSubjects(subjectsResponse);
    } catch (error) {

    } finally {
      setLoading(false);
    }
  };

  const handleFilterChange = (e: SelectChangeEvent | React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => {
    const { name, value } = e.target;
    setFilters((prev: StudentListFilters) => ({
      ...prev,
      [name]: value,
    }));
  };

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

  const filteredStudents = students.filter(student => {
    if (filters.name && !student.name.toLowerCase().includes(filters.name.toLowerCase())) {
      return false;
    }

    if (filters.subject) {
      const targetSubjectId = Number(filters.subject);
      const studentClassSubjects = student.classes.map(classId => {
        const foundClass = classes.find(c => c.id === classId);
        return foundClass ? foundClass.subject : null;
      });
      if (!studentClassSubjects.includes(targetSubjectId)) {
        return false;
      }
    }
  
    if (filters.classId) {
      if (filters.classId === 'UNASSIGNED') {
        if (student.classes.length > 0) return false;
      } else {
        if (!student.classes.includes(Number(filters.classId))) return false;
      }
    }
  
    return true;
  });

  const filteredClasses = classes.filter(c => !filters.subject || c.subject === Number(filters.subject));

  const handleEdit = (studentId: number) => {
    navigate(`/students/${studentId}/edit`);
  };

  const handleDeleteClick = (studentId: number, studentName: string) => {
    setDeleteTarget({ id: studentId, name: studentName });
    setDeleteDialogOpen(true);
  };

  const handleDeleteConfirm = async () => {
    if (!deleteTarget) return;

    try {
      const response = await studentAPI.deleteStudent(deleteTarget.id);
      setStudents(students.filter(s => s.id !== deleteTarget.id));
      setSnackbar({ open: true, message: response.message || '학생이 성공적으로 삭제되었습니다.', severity: 'success' });
    } catch (error: any) {
      // apiCall 은 서버의 detail 메시지를 error.message 로 넘겨준다
      const errorMessage = error.message || '학생 삭제에 실패했습니다.';
      setSnackbar({ open: true, message: errorMessage, severity: 'error' });
    }
    
    setDeleteDialogOpen(false);
    setDeleteTarget(null);
  };

  const handleDeleteCancel = () => {
    setDeleteDialogOpen(false);
    setDeleteTarget(null);
  };

  const handleAttendanceSubmit = async () => {
    if (!selectedStudent || !newAttendance.class_info) {
        setError('학생과 반을 모두 선택해야 합니다.');
        return;
    }

    if (!newAttendance.content) {
        setError('수업 내용을 입력해주세요.');
        return;
    }

    try {
      setError('');
      await attendanceAPI.createAttendance({
        ...newAttendance,
        student: selectedStudent.id,
        date: format(newAttendance.date, 'yyyy-MM-dd'),
        is_late: newAttendance.is_late === 'true',
      });

      setOpenAttendanceDialog(false);
      setSnackbar({ open: true, message: `${selectedStudent.name} 학생에게 출석 기록이 추가되었습니다.`, severity: 'success' });
    } catch (error: any) {
      setError(error.message || '출석 기록 추가 중 오류가 발생했습니다.');
    }
  };

  const [openSupplementaryDialog, setOpenSupplementaryDialog] = useState(false);
  const [supplementaryData, setSupplementaryData] = useState({
    date: new Date(),
    hour: '15',
    minute: '00',
    content: '',
  });

  const handleExamSubmit = async (shouldOpenSupplementary: boolean = false) => {
    if (!selectedStudent) return;

    const { category, name, max_score, grade, comment, is_unsubmitted, attendance } = newExam;
    const score = (category === 'REVIEW' || category === 'SCHOOL' || category === 'MOCK') 
      ? calculateScore(scoreInput, max_score)
      : 0;

    if (!name) {
      setError('시험 이름을 입력해주세요.');
      return;
    }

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
      setSnackbar({ open: true, message: `${selectedStudent.name} 학생에게 시험 기록이 추가되었습니다.`, severity: 'success' });
      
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
      const errText = error.response?.data?.detail || error.message || '시험 기록 추가 중 오류가 발생했습니다.';
      setError(errText);
      setSnackbar({ open: true, message: errText, severity: 'error' });
    }
  };

  const handleSupplementarySubmit = async () => {
    if (!selectedStudent) return;
    if (!supplementaryData.date || !supplementaryData.hour || !supplementaryData.minute || !supplementaryData.content) {
      setSnackbar({ open: true, message: '모든 필드를 입력해주세요.', severity: 'error' });
      return;
    }

    const hour = supplementaryData.hour.padStart(2, '0');
    const minute = supplementaryData.minute.padStart(2, '0');
    const formattedDate = `${format(supplementaryData.date, 'MM월 dd일')} ${hour}시 ${minute}분`;

    try {
      // 실제로 나갈 문자를 먼저 보여주고 확인받는다
      const preview = await notificationAPI.previewSupplementaryNotification(selectedStudent.id, formattedDate, supplementaryData.content);
      if (!window.confirm(`다음 내용으로 보냅니다.\n\n${preview.message}`)) return;
      const expected = fingerprintsOf([preview]);
      try {
        await notificationAPI.sendSupplementaryNotification(selectedStudent.id, formattedDate, supplementaryData.content, false, expected);
      } catch (err: any) {
        // 같은 내용으로 이미 보낸 적이 있으면 한 번 더 확인
        if (!isAlreadySent(err) || !window.confirm(`${err.message}\n\n그래도 다시 보낼까요?`)) throw err;
        await notificationAPI.sendSupplementaryNotification(selectedStudent.id, formattedDate, supplementaryData.content, true, expected);
      }
      setSnackbar({ open: true, message: '보강 안내 알림톡이 전송되었습니다.', severity: 'success' });
      setOpenSupplementaryDialog(false);
      setSupplementaryData({
        date: new Date(),
        hour: '15',
        minute: '00',
        content: '',
      });
    } catch (error: any) {
      setSnackbar({ open: true, message: error.message || '전송 중 오류가 발생했습니다.', severity: 'error' });
    }
  };

  const handleStudentSelectForExam = async (student: Student) => {
    setSelectedStudent(student);
    setError('');
    try {
      const attendances = await studentAPI.getAttendanceRecords(student.id);
      setStudentAttendances(attendances);
      
      setNewExam({
        name: '',
        category: 'REVIEW',
        score: 0,
        max_score: 100,
        grade: 'A',
        comment: '',
        is_unsubmitted: false,
        attendance: attendances.length > 0 ? attendances[0].id : null,
      });
      setScoreInput('0');

      setOpenExamDialog(true);
    } catch (error: any) {
      setSnackbar({ open: true, message: '출석 기록을 불러오는 중 오류가 발생했습니다.', severity: 'error' });
    }
  };
  
  const [sendTargets, setSendTargets] = useState<any[]>([]);
  const [loadingSendData, setLoadingSendData] = useState(false);

  /**
   * 알림톡 일괄 전송 미리보기 불러오기.
   * - 버튼으로 처음 열 때는 '업무 날짜'(새벽 4시 전이면 전날)로 시작
   * - 창이 열린 상태에서 날짜를 바꿨는데 그 날 출석이 없으면, 창은 그대로 두고 대상만 비운다
   */
  const loadSendTargetData = async (dateOverride?: string) => {
    if (filteredStudents.length === 0) {
      setSnackbar({ open: true, message: '전송할 학생이 없습니다.', severity: 'error' });
      return;
    }
    const targetDate = dateOverride ?? sendDate;
    const showNoTargets = () => {
      if (openSendDialog) setSendTargets([]);
      else
        setSnackbar({
          open: true,
          message: `${targetDate} 수업에 출석한 학생이 없습니다. (새벽 ${BUSINESS_DAY_START_HOUR}시 전에는 전날 수업 기준)`,
          severity: 'info',
        });
    };

    try {
      setLoadingSendData(true);
      setError('');
      const studentIds = filteredStudents.map(s => s.id);

      const previewData = await notificationAPI.getBulkNotificationPreview(studentIds, targetDate, useSubjectAverage);

      if (!previewData || previewData.length === 0) {
        showNoTargets();
        return;
      }

      setSendTargets(previewData);
      setOpenSendDialog(true);
    } catch (error: any) {
      const errorMessage = error.message || '전송 데이터를 불러오는 중 오류가 발생했습니다.';
      if (errorMessage.includes('전송할 출석 기록이 없습니다')) showNoTargets();
      else setSnackbar({ open: true, message: errorMessage, severity: 'error' });
    } finally {
      setLoadingSendData(false);
    }
  };

  /** '알림톡 일괄 전송' 버튼: 날짜를 업무 날짜로 맞추고 미리보기 */
  const openBulkSend = () => {
    const d = businessDateString();
    setSendDate(d);
    loadSendTargetData(d);
  };
  
  const handleSendKakaoNotification = async () => {
    try {
      setLoading(true);
      const studentIds = sendTargets.map(target => target.student.id);

      if (studentIds.length === 0) {
        setSnackbar({ open: true, message: '전송할 대상이 없습니다.', severity: 'warning' });
        setLoading(false);
        return;
      }

      // 미리보기와 같은 날짜로 보낸다 (자정을 넘겨 보내도 미리보기 때 고른 날짜 그대로)
      const response = await notificationAPI.sendBulkNotification(studentIds, sendDate, useSubjectAverage, resendDuplicates, fingerprintsOf(sendTargets));

      const successCount = response.success || 0;
      const failedCount = (response.failed_items || []).length;
      const skippedItems: any[] = response.skipped_items || [];
      const skippedCount = skippedItems.length;
      const changedCount = skippedItems.filter((i) => i.code === 'CHANGED').length;
      const alreadyCount = skippedItems.filter((i) => i.code === 'ALREADY_SENT').length;
      let skippedNote = '';
      if (alreadyCount > 0) skippedNote += ` (이미 같은 내용으로 보낸 ${alreadyCount}명은 다시 보내지 않았습니다)`;
      if (changedCount > 0) skippedNote += ` (미리보기 이후 내용이 바뀐 ${changedCount}명은 보내지 않았습니다. 다시 미리보기 후 보내주세요)`;

      if (failedCount > 0) {
        setSendResult({
          total: response.total || studentIds.length,
          success: successCount,
          failed: response.failed_items || [],
        });
        setOpenResultDialog(true);
      } else {
        setSnackbar({ 
          open: true, 
          message: `${successCount}명에게 알림톡을 성공적으로 전송했습니다.${skippedNote}`,
          severity: skippedCount > 0 ? 'info' : 'success' 
        });
      }
      
      setOpenSendDialog(false);
      setResendDuplicates(false);
    } catch (error: any) {
      const errorMessage = error.message || '알림톡 전송 중 오류가 발생했습니다.';
      setSnackbar({ open: true, message: errorMessage, severity: 'error' });
    } finally {
      setLoading(false);
    }
  };

  const handleRetryFailed = async () => {
    try {
      setLoading(true);
      const studentIds = sendResult.failed.map(item => item.student.id);

      if (studentIds.length === 0) return;

      const response = await notificationAPI.sendBulkNotification(studentIds, sendDate, useSubjectAverage);
      
      const newSuccessCount = sendResult.success + (response.success || 0);
      // 결과 불명 등으로 서버가 다시 보내지 않은 건(skipped)도 "아직 안 보냄" 으로 남겨 보여준다
      const skipped: any[] = response.skipped_items || [];
      const notSent = [
        ...(response.failed_items || []),
        ...skipped.map((item: any) => ({ ...item, error_code: item.code })),
      ];
      setSendResult({
        total: sendResult.total,
        success: newSuccessCount,
        failed: notSent,
      });

      if (notSent.length === 0) {
        setSnackbar({ open: true, message: '모든 실패 건이 재전송되었습니다.', severity: 'success' });
        setOpenResultDialog(false);
      } else if (skipped.length > 0) {
        setSnackbar({
          open: true,
          message: `${skipped.length}건은 이미 전달됐을 수 있어 자동으로 다시 보내지 않았습니다. 발송 이력을 확인해주세요.`,
          severity: 'warning',
        });
      }
    } catch (error: any) {
      setSnackbar({ open: true, message: '재전송 중 오류가 발생했습니다.', severity: 'error' });
    } finally {
      setLoading(false);
    }
  };

  const handleSnackbarClose = () => {
    setSnackbar(prev => ({ ...prev, open: false }));
  };

  const canEdit = user?.role !== 'ASSISTANT';

  if (loading && students.length === 0) {
    return <Container maxWidth="lg" sx={{ mt: 4 }}><Typography>로딩 중...</Typography></Container>;
  }

  return (
    <Container maxWidth="lg" sx={{ mt: 4 }}>
      <Box sx={{ display: 'flex', justifyContent: 'space-between', mb: 3 }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
          <Typography variant="h5" component="h1">학생 목록</Typography>
          <Chip 
            label={`${filteredStudents.length}명`} 
            variant="outlined" 
            color="primary" 
            size="small"
            sx={{ 
              fontWeight: 'bold',
              height: '24px',
              fontSize: '0.85rem'
            }}
          />
        </Box>
        <Box sx={{ display: 'flex', gap: 2 }}>
          <Tooltip title={`오늘 출석한 학생의 학부모님께 수업 결과 알림톡을 보냅니다. 새벽 ${BUSINESS_DAY_START_HOUR}시 전에는 전날 수업 기준 (보내기 전에 미리보기)`}>
            <span>
              <Button variant="contained" color="secondary" startIcon={<SendIcon />} onClick={openBulkSend} disabled={filteredStudents.length === 0 || loadingSendData}>
                {loadingSendData ? '불러오는 중...' : '알림톡 일괄 전송'}
              </Button>
            </span>
          </Tooltip>
          <Button variant="outlined" onClick={() => setOpenBulkRecordDialog(true)} disabled={filteredStudents.length === 0}>
            출석·시험 일괄 입력
          </Button>
          {canEdit && <Button variant="outlined" color="primary" onClick={() => setOpenImportDialog(true)}>엑셀로 등록</Button>}
          {canEdit && <Button variant="contained" color="primary" onClick={() => navigate('/students/new')}>학생 추가</Button>}
        </Box>
      </Box>

      <Paper sx={{ p: 2, mb: 3 }}>
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
          <Box sx={{ display: 'flex', gap: 2 }}>
            <FormControl fullWidth>
              <InputLabel>과목</InputLabel>
              <Select name="subject" value={filters.subject} onChange={handleFilterChange} label="과목">
                <MenuItem value="">전체</MenuItem>
                {subjects.map(s => (
                  <MenuItem key={s.id} value={s.id.toString()}>{s.name}</MenuItem>
                ))}
              </Select>
            </FormControl>
            <FormControl fullWidth>
              <InputLabel>반</InputLabel>
              <Select name="classId" value={filters.classId} onChange={handleFilterChange} label="반">
                <MenuItem value="">전체</MenuItem>
                <MenuItem value="UNASSIGNED">반 미배정</MenuItem>
                {filteredClasses.map((classItem) => (
                  <MenuItem key={classItem.id} value={classItem.id}>{classItem.name}</MenuItem>
                ))}
              </Select>
            </FormControl>
          </Box>
          <TextField
            fullWidth
            label="학생 이름 검색"
            name="name"
            value={filters.name}
            onChange={handleFilterChange}
            placeholder="학생 이름을 입력하세요"
            variant="outlined"
          />
        </Box>
      </Paper>

      <TableContainer component={Paper} sx={{ maxHeight: 800 }}>
        <Table stickyHeader>
          <TableHead>
            <TableRow>
              <TableCell sx={{ whiteSpace: 'nowrap' }}>ID</TableCell>
              <TableCell sx={{ whiteSpace: 'nowrap' }}>이름</TableCell>
              <TableCell>수강 반</TableCell>
              <TableCell sx={{ whiteSpace: 'nowrap' }}>학교</TableCell>
              {user?.role !== 'ASSISTANT' && (
                <>
                  <TableCell sx={{ whiteSpace: 'nowrap' }}>부모님 전화번호</TableCell>
                  <TableCell sx={{ whiteSpace: 'nowrap' }}>학생 전화번호</TableCell>
                </>
              )}
              <TableCell sx={{ whiteSpace: 'nowrap' }}>관리</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {filteredStudents.map((student) => (
              <TableRow key={student.id}>
                <TableCell sx={{ whiteSpace: 'nowrap' }}>{student.id}</TableCell>
                <TableCell sx={{ whiteSpace: 'nowrap' }}>{student.name}</TableCell>
                <TableCell>
                  {student.classes.map(classId => {
                    const className = classes.find(c => c.id === classId)?.name;
                    return <Chip key={classId} label={className || '알 수 없는 반'} size="small" sx={{ mr: 0.5, mb: 0.5 }} />;
                  })}
                </TableCell>
                <TableCell sx={{ whiteSpace: 'nowrap' }}>{student.school || '-'}</TableCell>
                {user?.role !== 'ASSISTANT' && (
                  <>
                    <TableCell sx={{ whiteSpace: 'nowrap' }}>{student.parent_phone}</TableCell>
                    <TableCell sx={{ whiteSpace: 'nowrap' }}>{student.student_phone || '-'}</TableCell>
                  </>
                )}
                <TableCell sx={{ whiteSpace: 'nowrap' }}>
                  <Box sx={{ display: 'flex', gap: 0.5 }}>
                    <Tooltip title="출석 기록 추가">
                      <IconButton 
                        size="small" 
                        onClick={() => { 
                          setSelectedStudent(student); 
                          setNewAttendance({
                            ...newAttendance,
                            class_info: student.classes[0] || null,
                            is_late: 'false',
                            date: businessDate() // 새벽 4시 전이면 전날
                          });
                          setOpenAttendanceDialog(true); 
                        }} 
                        color="info"
                      >
                        <AssignmentIcon />
                      </IconButton>
                    </Tooltip>
                    <Tooltip title="시험 기록 추가"><IconButton size="small" onClick={() => handleStudentSelectForExam(student)} color="warning"><SchoolIcon /></IconButton></Tooltip>
                    <Tooltip title="학생 관리"><IconButton size="small" onClick={() => navigate(`/students/${student.id}/management`, { state: { filteredStudentIds: filteredStudents.map(s => s.id) } })} color="default"><NoteIcon /></IconButton></Tooltip>
                    {canEdit && (
                      <>
                        <Tooltip title="수정"><IconButton size="small" onClick={() => handleEdit(student.id)} color="primary"><EditIcon /></IconButton></Tooltip>
                        <Tooltip title="삭제"><IconButton size="small" onClick={() => handleDeleteClick(student.id, student.name)} color="error"><DeleteIcon /></IconButton></Tooltip>
                      </>
                    )}
                  </Box>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </TableContainer>
      
       <Dialog open={deleteDialogOpen} onClose={handleDeleteCancel}>
        <DialogTitle>학생 삭제 확인</DialogTitle>
        <DialogContent>
          <DialogContentText>
            <strong>{deleteTarget?.name}</strong> 학생을 삭제하시겠습니까? 이 작업은 되돌릴 수 없으며, 관련된 모든 출석 및 시험 기록이 삭제됩니다.
          </DialogContentText>
        </DialogContent>
        <DialogActions>
          <Button onClick={handleDeleteCancel}>취소</Button>
          <Button onClick={handleDeleteConfirm} color="error">삭제</Button>
        </DialogActions>
      </Dialog>

      <Dialog open={openAttendanceDialog} onClose={() => setOpenAttendanceDialog(false)} maxWidth="sm" fullWidth>
        <DialogTitle>출석 기록 추가: {selectedStudent?.name}</DialogTitle>
        <DialogContent>
            {error && <Alert severity="error" sx={{ mt: 2, mb: 1 }}>{error}</Alert>}
            <FormControl fullWidth sx={{ mt: 2, mb: 2 }}>
                <InputLabel>수업 선택</InputLabel>
                <Select
                    value={newAttendance.class_info || ''}
                    label="수업 선택"
                    onChange={(e) => setNewAttendance({ ...newAttendance, class_info: e.target.value as number })}
                >
                    {selectedStudent?.classes.map(classId => {
                        const classInfo = classes.find(c => c.id === classId);
                        return <MenuItem key={classId} value={classId}>{classInfo?.name}</MenuItem>
                    })}
                </Select>
            </FormControl>
            <LocalizationProvider dateAdapter={AdapterDateFns}>
                <DatePicker label="날짜" value={newAttendance.date} onChange={(date) => setNewAttendance({ ...newAttendance, date: date || new Date() })} sx={{ width: '100%', mb: 2 }}/>
            </LocalizationProvider>
            <FormControl fullWidth sx={{ mb: 2 }}>
                <InputLabel>수업 종류</InputLabel>
                <Select value={newAttendance.class_type} label="수업 종류" onChange={(e) => setNewAttendance({ ...newAttendance, class_type: e.target.value })}>
                    <MenuItem value="REGULAR">정규</MenuItem>
                    <MenuItem value="MAKEUP">대체</MenuItem>
                    <MenuItem value="EXTRA">보강</MenuItem>
                    <MenuItem value="ADDITIONAL">추가</MenuItem>
                </Select>
            </FormControl>
            <TextField fullWidth multiline rows={3} label="수업 내용" value={newAttendance.content} onChange={(e) => setNewAttendance({ ...newAttendance, content: e.target.value })} sx={{ mb: 2 }}/>
            <FormControl fullWidth sx={{ mb: 2 }}>
                <InputLabel>출결</InputLabel>
                <Select value={newAttendance.is_late} label="출결" onChange={(e) => setNewAttendance({ ...newAttendance, is_late: e.target.value })}>
                    <MenuItem value="false">출석</MenuItem>
                    <MenuItem value="true">지각</MenuItem>
                </Select>
            </FormControl>
            <Typography gutterBottom>숙제 이행도: {newAttendance.homework_completion}%</Typography>
            <Slider value={newAttendance.homework_completion} onChange={(_, value) => setNewAttendance({ ...newAttendance, homework_completion: value as number })} min={0} max={100} step={10} marks valueLabelDisplay="auto" />
            <Typography gutterBottom>숙제 정답률: {newAttendance.homework_accuracy}%</Typography>
            <Slider value={newAttendance.homework_accuracy} onChange={(_, value) => setNewAttendance({ ...newAttendance, homework_accuracy: value as number })} min={0} max={100} step={10} marks valueLabelDisplay="auto" />
        </DialogContent>
        <DialogActions>
            <Button onClick={() => setOpenAttendanceDialog(false)}>취소</Button>
            <Button onClick={handleAttendanceSubmit} variant="contained">추가</Button>
        </DialogActions>
      </Dialog>
      
      <Dialog open={openExamDialog} onClose={() => setOpenExamDialog(false)} sx={{ '& .MuiDialog-paper': { width: '500px' } }}>
        <DialogTitle>시험 기록 추가: {selectedStudent?.name}</DialogTitle>
        <DialogContent>
          {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
          <FormControl fullWidth sx={{ mt: 2, mb: 2 }}>
            <InputLabel id="attendance-label">수업 (날짜 · 반)</InputLabel>
            <Select
              labelId="attendance-label"
              value={newExam.attendance || ''}
              label="수업 (날짜 · 반)"
              onChange={(e) => setNewExam({ ...newExam, attendance: e.target.value as number })}
              MenuProps={{
                PaperProps: {
                  style: {
                    maxHeight: 300,
                  },
                },
              }}
            >
              {studentAttendances.map((attendance) => (
                <MenuItem key={attendance.id} value={attendance.id}>
                  {`${attendance.date} · ${attendance.class_info_name || '알 수 없는 반'}`}
                </MenuItem>
              ))}
            </Select>
            <FormHelperText>시험을 본 수업을 고르세요 (출석 기록이 있는 수업만 나와요)</FormHelperText>
          </FormControl>
          <FormControl fullWidth sx={{ mb: 2 }}>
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
            required
          />

          <FormControlLabel
            control={
              <Checkbox
                checked={newExam.is_unsubmitted}
                onChange={(e) => setNewExam({ ...newExam, is_unsubmitted: e.target.checked })}
                color="error"
              />
            }
            label={<Typography variant="body2">미제출</Typography>}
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
                  helperText="예: 85 · 80+5 · -5 (만점에서 5점 감점)"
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
                  helperText="예: 45 · 40+5 · -5 (만점에서 5점 감점)"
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
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setOpenExamDialog(false)}>취소</Button>
          {newExam.is_unsubmitted && (
            <Button onClick={() => handleExamSubmit(true)} variant="contained" color="secondary">
              저장 및 보강 안내
            </Button>
          )}
          <Button onClick={() => handleExamSubmit(false)} variant="contained" color="primary">추가</Button>
        </DialogActions>
      </Dialog>
      
      <Dialog 
        open={openSendDialog} 
        onClose={() => {
          if (!loading) {
            setOpenSendDialog(false);
            setSendTargets([]);
            setUseSubjectAverage(false);
          }
        }}
        maxWidth="lg"
        fullWidth
      >
        <DialogTitle>일괄 알림톡 전송 확인</DialogTitle>
        <DialogContent>
          <Box sx={{ mb: 2, display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap' }}>
            <TextField
              size="small"
              type="date"
              label="수업 날짜"
              value={sendDate}
              onChange={(e) => e.target.value && setSendDate(e.target.value)}
              InputLabelProps={{ shrink: true }}
              disabled={loading || loadingSendData}
              sx={{ width: 170 }}
            />
            <Typography>
              {loadingSendData ? (
                '불러오는 중...'
              ) : sendTargets.length > 0 ? (
                <>이 날 출석한 학생 <strong>{sendTargets.length}명</strong>의 학부모님께 보냅니다.</>
              ) : (
                '이 날 출석한 학생이 없어요. 날짜를 확인해주세요.'
              )}
            </Typography>
          </Box>
          {sendDate !== format(new Date(), 'yyyy-MM-dd') && (
            <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: -1, mb: 2 }}>
              오늘이 아닌 날짜예요. {new Date().getHours() < BUSINESS_DAY_START_HOUR ? `새벽 ${BUSINESS_DAY_START_HOUR}시 전이라 전날 수업으로 맞춰뒀어요.` : ''}
            </Typography>
          )}
          <Box sx={{ mb: 2, display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap' }}>
            <Typography variant="subtitle2">비교할 평균</Typography>
            <ToggleButtonGroup
              exclusive
              size="small"
              color="primary"
              value={useSubjectAverage ? 'subject' : 'class'}
              onChange={(_, v: 'class' | 'subject' | null) => v && setUseSubjectAverage(v === 'subject')}
              aria-label="알림톡에 넣을 평균 기준"
            >
              <ToggleButton value="class" sx={{ px: 2 }}>반 평균</ToggleButton>
              <ToggleButton value="subject" sx={{ px: 2 }}>전체 평균</ToggleButton>
            </ToggleButtonGroup>
          </Box>
          {sendTargets.some((t) => t.already_sent) && (
            <Alert severity="warning" sx={{ mb: 2 }}>
              {sendTargets.filter((t) => t.already_sent).length}명은 같은 내용으로 이미 보낸 기록이 있어 기본적으로 다시 보내지 않습니다.
              <Box sx={{ mt: 1 }}>
                <FormControlLabel
                control={<Checkbox checked={resendDuplicates} onChange={(e) => setResendDuplicates(e.target.checked)} />}
                label={<Typography variant="body2">이미 보낸 학생에게도 다시 보내기</Typography>}
              />
              </Box>
            </Alert>
          )}
          <Divider sx={{ my: 2 }} />
          <Typography variant="h6" sx={{ mb: 2 }}>보낼 내용 미리보기</Typography>
          <Box sx={{ maxHeight: 400, overflow: 'auto', mb: 2 }}>
            {sendTargets.map((target, index) => (
              <Box key={index} sx={{ mb: 3, p: 2, border: '1px solid #e0e0e0', borderRadius: 1 }}>
                <Typography variant="h6" sx={{ mb: 1, color: 'primary.main' }}>
                  {target.student.name} 학생
                  <AlreadySentChip info={target.already_sent} />
                </Typography>
                <Typography variant="body2" sx={{ mb: 1 }}><strong>학부모 연락처:</strong> {target.student.parent_phone}</Typography>
                <MessagePreview text={target.message} />
              </Box>
            ))}
          </Box>
          <Alert severity="warning" sx={{ mb: 2 }}>보내면 취소할 수 없어요. 내용을 확인한 뒤 보내주세요.</Alert>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => { setOpenSendDialog(false); setSendTargets([]); setUseSubjectAverage(false); }} variant="outlined" disabled={loading}>취소</Button>
          <Button
            onClick={handleSendKakaoNotification}
            color="primary"
            variant="contained"
            disabled={loading || loadingSendData || sendTargets.filter((t) => resendDuplicates || !t.already_sent).length === 0}
          >
            {loading ? <CircularProgress size={24} /> : `${sendTargets.filter((t) => resendDuplicates || !t.already_sent).length}명에게 보내기`}
          </Button>
        </DialogActions>
      </Dialog>

      <Dialog open={openResultDialog} onClose={() => !loading && setOpenResultDialog(false)} maxWidth="sm" fullWidth>
        <DialogTitle>알림톡 전송 결과</DialogTitle>
        <DialogContent>
          <Box sx={{ textAlign: 'center', my: 2 }}>
            <Typography variant="h4" color={sendResult.failed.length > 0 ? "warning.main" : "success.main"}>
              {sendResult.success} / {sendResult.total} 성공
            </Typography>
            {sendResult.failed.length > 0 && (
              <Typography variant="body1" color="error" sx={{ mt: 1 }}>
                {sendResult.failed.length}건의 전송 실패가 발생했습니다.
              </Typography>
            )}
          </Box>
          {sendResult.failed.length > 0 && (
            <>
              <Divider sx={{ my: 2 }} />
              <Typography variant="h6" gutterBottom>실패 목록</Typography>
              <Box sx={{ maxHeight: 200, overflow: 'auto' }}>
                {sendResult.failed.map((item, idx) => (
                  <Box key={idx} sx={{ p: 1, borderBottom: '1px solid #eee', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <Box>
                      <Typography>{item.student.name}</Typography>
                      <Typography variant="body2" color="text.secondary">{item.student.parent_phone}</Typography>
                      {item.skip_reason && (
                        <Typography variant="caption" color="warning.main" display="block">{item.skip_reason}</Typography>
                      )}
                    </Box>
                    {item.error_code === 'K120' && (
                      <Chip label="알림톡 차단됨" size="small" color="error" variant="outlined" />
                    )}
                    {item.error_code === 'UNKNOWN' && (
                      <Chip label="결과 불명" size="small" color="warning" variant="outlined" />
                    )}
                  </Box>
                ))}
              </Box>
              {sendResult.failed.some(item => item.error_code === 'K120') && (
                <Typography variant="body2" color="error" sx={{ mt: 2, fontWeight: 'bold', textAlign: 'center' }}>
                  ※ 알림차단에 해당하는 학생의 경우 실장 선생님께 알려주세요.
                </Typography>
              )}
            </>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setOpenResultDialog(false)} disabled={loading}>닫기</Button>
          {sendResult.failed.some(item => item.error_code !== 'K120') && (
            <Button onClick={handleRetryFailed} color="primary" variant="contained" disabled={loading} startIcon={loading ? <CircularProgress size={20} /> : <SendIcon />}>
              {loading ? '재전송 중...' : '실패 건 재전송'}
            </Button>
          )}
        </DialogActions>
      </Dialog>
      
      <Dialog open={openSupplementaryDialog} onClose={() => setOpenSupplementaryDialog(false)} maxWidth="sm" fullWidth>
        <DialogTitle>보강 안내 알림톡 전송: {selectedStudent?.name}</DialogTitle>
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
            {`${selectedStudent?.name} 학생 보강 수업 안내

■ 보강 일시: ${format(supplementaryData.date, 'MM월 dd일')} ${supplementaryData.hour}시 ${supplementaryData.minute}분

■ 보강 내용:
${supplementaryData.content || '(내용 입력)'}

늦지 않게 보내주세요`}
          </Box>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setOpenSupplementaryDialog(false)}>취소</Button>
          <Button onClick={handleSupplementarySubmit} variant="contained" color="secondary">
            보강 안내 보내기
          </Button>
        </DialogActions>
      </Dialog>
      
      <StudentImportDialog
        open={openImportDialog}
        onClose={() => setOpenImportDialog(false)}
        onImported={(message) => {
          setSnackbar({ open: true, message, severity: 'success' });
          fetchData();
        }}
      />

      <BulkRecordDialog
        open={openBulkRecordDialog}
        onClose={() => setOpenBulkRecordDialog(false)}
        students={filteredStudents}
        classes={classes}
        defaultClassId={filters.classId && filters.classId !== 'UNASSIGNED' ? Number(filters.classId) : null}
        onSaved={(message) => setSnackbar({ open: true, message, severity: 'success' })}
      />

      <Snackbar open={snackbar.open} autoHideDuration={6000} onClose={handleSnackbarClose} anchorOrigin={{ vertical: 'top', horizontal: 'center' }}>
        <Alert onClose={handleSnackbarClose} severity={snackbar.severity} sx={{ width: '100%' }}>
          {snackbar.message}
        </Alert>
      </Snackbar>
    </Container>
  );
};

export default StudentList;
