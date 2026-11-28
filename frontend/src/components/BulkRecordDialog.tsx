import React, { useEffect, useMemo, useState } from 'react';
import {
  Alert,
  Box,
  Button,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormControl,
  IconButton,
  InputLabel,
  MenuItem,
  Select,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  ToggleButton,
  ToggleButtonGroup,
  Typography,
  Tooltip,
} from '@mui/material';
import AddIcon from '@mui/icons-material/Add';
import DeleteIcon from '@mui/icons-material/Delete';
import { attendanceAPI } from '../services/api';

/**
 * 출석·시험 일괄 입력
 *
 * - 현재 목록(필터된 학생)을 그대로 표로 보여주고, 학생마다 출석/지각/결석과 시험 결과를 고른다.
 * - 결석: 출석·시험 기록을 만들지 않는다.
 * - 시험마다 "점수(등급) / 미제출 / 미응시" 를 고른다. 미응시는 기록하지 않는다.
 * - 같은 날·같은 반 출석이 이미 있는 학생은 "건너뛰기" 또는 "새 값으로 덮어쓰기" 중 선택.
 * - "미리 확인" 으로 저장 없이 결과를 먼저 보고, 오류가 없으면 "저장".
 */

interface StudentLite {
  id: number;
  name: string;
  classes: number[];
}

interface ClassLite {
  id: number;
  name: string;
  subject_detail?: { id: number; name: string } | null;
}

type ExamCategory = 'REVIEW' | 'SCHOOL' | 'MOCK' | 'ESSAY' | 'ORAL';
type ExamResult = 'scored' | 'unsubmitted' | 'not_taken';
type AttendanceStatus = 'present' | 'late' | 'absent';

interface ExamDef {
  key: string;
  name: string;
  category: ExamCategory;
  max_score: string;
}

interface ExamCell {
  result: ExamResult;
  score: string;
  grade: string;
}

interface RowState {
  status: AttendanceStatus;
  // 선택한 반 학생이 아닌데 사용자가 직접 출석/지각을 고른 경우 (보강 등)
  allowNotEnrolled: boolean;
  homework_completion: string;
  homework_accuracy: string;
  exams: Record<string, ExamCell>;
}

const CATEGORY_LABELS: Record<ExamCategory, string> = {
  REVIEW: '복습테스트',
  SCHOOL: '학교기출',
  MOCK: '모의고사',
  ESSAY: '서술테스트',
  ORAL: '구술테스트',
};
const GRADES = ['A+', 'A', 'A-', 'B+', 'B', 'B-', 'C+', 'C', 'C-', 'D', 'F'];
const isScoreCategory = (c: ExamCategory) => c === 'REVIEW' || c === 'SCHOOL' || c === 'MOCK';

const todayString = () => {
  const d = new Date();
  const pad = (n: number) => n.toString().padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
};

const emptyCell = (): ExamCell => ({ result: 'scored', score: '', grade: 'A' });

interface Props {
  open: boolean;
  onClose: () => void;
  students: StudentLite[];
  classes: ClassLite[];
  defaultClassId?: number | null;
  onSaved: (message: string) => void;
}

const BulkRecordDialog: React.FC<Props> = ({ open, onClose, students, classes, defaultClassId, onSaved }) => {
  const [classId, setClassId] = useState<number | ''>('');
  const [date, setDate] = useState(todayString());
  const [classType, setClassType] = useState('REGULAR');
  const [content, setContent] = useState('');
  const [onConflict, setOnConflict] = useState<'skip' | 'overwrite'>('skip');
  const [exams, setExams] = useState<ExamDef[]>([]);
  const [rows, setRows] = useState<Record<number, RowState>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [preview, setPreview] = useState<any | null>(null);
  const [rowErrors, setRowErrors] = useState<Record<number, string[]>>({});
  const [rowActions, setRowActions] = useState<Record<number, string>>({});

  const selectableClasses = useMemo(() => classes.filter((c) => c.name !== '퇴원'), [classes]);

  useEffect(() => {
    if (!open) return;
    const initialClass =
      defaultClassId && selectableClasses.some((c) => c.id === defaultClassId) ? defaultClassId : '';
    setClassId(initialClass);
    setDate(todayString());
    setClassType('REGULAR');
    setContent('');
    setOnConflict('skip');
    setExams([]);
    const init: Record<number, RowState> = {};
    students.forEach((s) => {
      init[s.id] = {
        status: defaultStatus(s, initialClass),
        allowNotEnrolled: false,
        homework_completion: '100',
        homework_accuracy: '100',
        exams: {},
      };
    });
    setRows(init);
    setPreview(null);
    setRowErrors({});
    setRowActions({});
    setError('');
    // 열릴 때 한 번만 초기화 (부모가 다시 그려져도 입력값이 지워지지 않게)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  // 반 학생은 "출석", 반에 다니지 않는 학생은 "결석"(= 입력 안 함) 이 기본
  function defaultStatus(s: StudentLite, cls: number | ''): AttendanceStatus {
    return cls === '' || s.classes.includes(cls as number) ? 'present' : 'absent';
  }

  const changeClass = (cls: number) => {
    setClassId(cls);
    setRows((prev) => {
      const next: Record<number, RowState> = {};
      students.forEach((s) => {
        next[s.id] = { ...prev[s.id], status: defaultStatus(s, cls), allowNotEnrolled: false };
      });
      return next;
    });
    invalidate();
  };

  const invalidate = () => {
    setPreview(null);
    setRowErrors({});
    setRowActions({});
  };

  const updateRow = (sid: number, patch: Partial<RowState>) => {
    setRows((prev) => {
      const next = { ...prev[sid], ...patch };
      if (patch.status) {
        // 반 밖 학생의 출석을 직접 고르면 "일부러 넣는 것" 으로 표시
        const student = students.find((s) => s.id === sid);
        const enrolled = classId === '' || !!student?.classes.includes(classId as number);
        next.allowNotEnrolled = !enrolled && patch.status !== 'absent';
      }
      return { ...prev, [sid]: next };
    });
    invalidate();
  };

  const updateCell = (sid: number, key: string, patch: Partial<ExamCell>) => {
    setRows((prev) => {
      const row = prev[sid];
      const cell = { ...(row.exams[key] ?? emptyCell()), ...patch };
      return { ...prev, [sid]: { ...row, exams: { ...row.exams, [key]: cell } } };
    });
    invalidate();
  };

  const addExam = () => {
    const key = `e${Date.now()}`;
    setExams((prev) => [...prev, { key, name: '', category: 'REVIEW', max_score: '100' }]);
    invalidate();
  };

  const updateExam = (key: string, patch: Partial<ExamDef>) => {
    setExams((prev) =>
      prev.map((e) => {
        if (e.key !== key) return e;
        const next = { ...e, ...patch };
        if (patch.category === 'MOCK' && !e.max_score) next.max_score = '50';
        return next;
      })
    );
    invalidate();
  };

  const removeExam = (key: string) => {
    setExams((prev) => prev.filter((e) => e.key !== key));
    invalidate();
  };

  // "모두 출석" 은 선택한 반 학생만 출석으로 (반 밖 학생은 그대로 결석)
  const setAllStatus = (status: AttendanceStatus) => {
    setRows((prev) => {
      const next: Record<number, RowState> = {};
      students.forEach((s) => {
        const row = prev[s.id];
        const target = status === 'present' ? defaultStatus(s, classId) : status;
        next[s.id] = { ...row, status: target, allowNotEnrolled: false };
      });
      return next;
    });
    invalidate();
  };

  const buildPayload = (dryRun: boolean) => ({
    class_info: classId,
    date,
    class_type: classType,
    content,
    on_conflict: onConflict,
    dry_run: dryRun,
    exams: exams.map((e) => ({
      key: e.key,
      name: e.name.trim(),
      category: e.category,
      max_score: isScoreCategory(e.category) ? Number(e.max_score) || null : null,
    })),
    records: students.map((s) => {
      const row = rows[s.id];
      const examEntries: Record<string, any> = {};
      exams.forEach((e) => {
        const cell = row?.exams[e.key] ?? emptyCell();
        examEntries[e.key] = {
          result: cell.result,
          score: cell.score === '' ? null : Number(cell.score),
          grade: cell.grade,
        };
      });
      return {
        student: s.id,
        status: row?.status ?? 'present',
        allow_not_enrolled: row?.allowNotEnrolled ?? false,
        homework_completion: Number(row?.homework_completion ?? 100),
        homework_accuracy: Number(row?.homework_accuracy ?? 100),
        exams: examEntries,
      };
    }),
  });

  const applyResult = (data: any) => {
    const errs: Record<number, string[]> = {};
    const acts: Record<number, string> = {};
    (data?.rows ?? []).forEach((r: any) => {
      if (r.errors?.length) errs[r.student] = r.errors;
      if (r.action) acts[r.student] = r.action;
    });
    setRowErrors(errs);
    setRowActions(acts);
  };

  const run = async (dryRun: boolean) => {
    if (!classId) {
      setError('반을 선택해주세요.');
      return;
    }
    if (!content.trim()) {
      setError('수업 내용을 입력해주세요.');
      return;
    }
    try {
      setBusy(true);
      setError('');
      const data = await attendanceAPI.bulkRecord(buildPayload(dryRun));
      applyResult(data);
      if (dryRun) {
        setPreview(data.summary);
      } else {
        const s = data.summary;
        onSaved(
          `출석 ${s.attendance_created}건 생성, ${s.attendance_updated}건 수정, 시험 ${s.exams_created}건 생성, ${s.exams_updated}건 수정` +
            (s.skipped_existing ? ` (기존 기록이 있어 건너뛴 학생 ${s.skipped_existing}명)` : '')
        );
        onClose();
      }
    } catch (err: any) {
      setError(err.message || '저장 중 오류가 발생했습니다.');
      if (err.data) applyResult(err.data);
      setPreview(null);
    } finally {
      setBusy(false);
    }
  };

  const ACTION_LABEL: Record<string, string> = {
    created: '새로 입력',
    updated: '덮어씀',
    skipped_existing: '기존 기록 있음 → 건너뜀',
    absent: '결석',
  };

  return (
    <Dialog open={open} onClose={() => !busy && onClose()} maxWidth="xl" fullWidth>
      <DialogTitle>출석·시험 일괄 입력 ({students.length}명)</DialogTitle>
      <DialogContent>
        <Alert severity="info" sx={{ mb: 2 }}>
          <Typography variant="body2" sx={{ fontWeight: 600, mb: 0.5 }}>
            지금 목록의 학생 {students.length}명에게 한 번에 입력해요.
          </Typography>
          <Box component="ul" sx={{ m: 0, pl: 2.5, '& li': { typography: 'body2' } }}>
            <li>결석한 학생 → 기록을 만들지 않아요</li>
            <li>시험을 안 본 학생 → 그 시험을 "미응시"로</li>
            <li>"미리 확인"으로 결과를 본 뒤 저장하세요</li>
          </Box>
        </Alert>

        <Box sx={{ display: 'flex', gap: 2, flexWrap: 'wrap', mb: 2 }}>
          <FormControl sx={{ minWidth: 220 }} size="small" required>
            <InputLabel>반</InputLabel>
            <Select
              label="반"
              value={classId}
              onChange={(e) => changeClass(e.target.value as number)}
            >
              {selectableClasses.map((c) => (
                <MenuItem key={c.id} value={c.id}>
                  {c.name}
                  {c.subject_detail ? ` (${c.subject_detail.name})` : ''}
                </MenuItem>
              ))}
            </Select>
          </FormControl>
          <TextField
            size="small"
            type="date"
            label="날짜"
            value={date}
            onChange={(e) => {
              setDate(e.target.value);
              invalidate();
            }}
            InputLabelProps={{ shrink: true }}
          />
          <FormControl sx={{ minWidth: 140 }} size="small">
            <InputLabel>수업 종류</InputLabel>
            <Select
              label="수업 종류"
              value={classType}
              onChange={(e) => {
                setClassType(e.target.value);
                invalidate();
              }}
            >
              <MenuItem value="REGULAR">정규</MenuItem>
              <MenuItem value="MAKEUP">대체</MenuItem>
              <MenuItem value="EXTRA">보강</MenuItem>
              <MenuItem value="ADDITIONAL">추가</MenuItem>
            </Select>
          </FormControl>
          <TextField
            size="small"
            required
            label="수업 내용 (모든 학생 공통)"
            value={content}
            onChange={(e) => {
              setContent(e.target.value);
              invalidate();
            }}
            sx={{ flex: 1, minWidth: 260 }}
          />
        </Box>

        <Box sx={{ mb: 2, display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap' }}>
          <Typography variant="subtitle2">이미 기록이 있으면</Typography>
          <ToggleButtonGroup
            exclusive
            size="small"
            color="primary"
            value={onConflict}
            onChange={(_, v: 'skip' | 'overwrite' | null) => {
              if (!v) return; // 둘 중 하나는 항상 선택
              setOnConflict(v);
              invalidate();
            }}
            aria-label="같은 날·같은 반 출석 기록이 이미 있는 학생 처리"
          >
            <ToggleButton value="skip" sx={{ px: 2 }}>
              건너뛰기
            </ToggleButton>
            <ToggleButton value="overwrite" sx={{ px: 2 }}>
              덮어쓰기
            </ToggleButton>
          </ToggleButtonGroup>
          <Typography variant="caption" color="text.secondary">
            {onConflict === 'skip'
              ? '같은 날·같은 반 출석이 있는 학생은 그대로 둬요.'
              : '출석과 같은 이름의 시험을 새 값으로 바꿔요. 미응시로 둔 시험은 기존 기록을 유지해요.'}
          </Typography>
        </Box>

        <Box sx={{ mb: 2 }}>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1 }}>
            <Typography variant="subtitle2">시험</Typography>
            <Button size="small" startIcon={<AddIcon />} onClick={addExam} disabled={exams.length >= 10}>
              시험 추가
            </Button>
          </Box>
          {exams.map((e) => (
            <Box key={e.key} sx={{ display: 'flex', gap: 1, mb: 1, alignItems: 'center', flexWrap: 'wrap' }}>
              <TextField
                size="small"
                label="시험 이름"
                value={e.name}
                onChange={(ev) => updateExam(e.key, { name: ev.target.value })}
              />
              <FormControl size="small" sx={{ minWidth: 140 }}>
                <InputLabel>종류</InputLabel>
                <Select
                  label="종류"
                  value={e.category}
                  onChange={(ev) => updateExam(e.key, { category: ev.target.value as ExamCategory })}
                >
                  {(Object.keys(CATEGORY_LABELS) as ExamCategory[]).map((c) => (
                    <MenuItem key={c} value={c}>
                      {CATEGORY_LABELS[c]}
                    </MenuItem>
                  ))}
                </Select>
              </FormControl>
              {isScoreCategory(e.category) && (
                <TextField
                  size="small"
                  type="number"
                  label="만점"
                  value={e.max_score}
                  onChange={(ev) => updateExam(e.key, { max_score: ev.target.value })}
                  sx={{ width: 100 }}
                />
              )}
              <Tooltip title="이 시험 빼기"><IconButton size="small" onClick={() => removeExam(e.key)}>
                <DeleteIcon fontSize="small" />
              </IconButton></Tooltip>
            </Box>
          ))}
        </Box>

        <Box sx={{ display: 'flex', gap: 1, mb: 1 }}>
          <Button size="small" variant="outlined" onClick={() => setAllStatus('present')}>
            반 학생 모두 출석
          </Button>
          <Button size="small" variant="outlined" onClick={() => setAllStatus('absent')}>
            모두 결석
          </Button>
        </Box>

        <TableContainer sx={{ maxHeight: 420 }}>
          <Table size="small" stickyHeader>
            <TableHead>
              <TableRow>
                <TableCell>학생</TableCell>
                <TableCell>출석</TableCell>
                <TableCell>숙제 이행도(%)</TableCell>
                <TableCell>숙제 정답률(%)</TableCell>
                {exams.map((e) => (
                  <TableCell key={e.key}>{e.name || '(이름 없음)'}</TableCell>
                ))}
                <TableCell>결과</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {students.map((s) => {
                const row = rows[s.id];
                if (!row) return null;
                const absent = row.status === 'absent';
                const notInClass = classId !== '' && !s.classes.includes(classId as number);
                return (
                  <TableRow key={s.id} sx={rowErrors[s.id] ? { backgroundColor: '#fff4f4' } : undefined}>
                    <TableCell sx={{ whiteSpace: 'nowrap' }}>
                      {s.name}
                      {notInClass && (
                        <Typography variant="caption" color="warning.main" display="block">
                          선택한 반 학생 아님 (출석을 고르면 입력됨)
                        </Typography>
                      )}
                    </TableCell>
                    <TableCell>
                      <Select
                        size="small"
                        value={row.status}
                        onChange={(e) => updateRow(s.id, { status: e.target.value as AttendanceStatus })}
                      >
                        <MenuItem value="present">출석</MenuItem>
                        <MenuItem value="late">지각</MenuItem>
                        <MenuItem value="absent">결석</MenuItem>
                      </Select>
                    </TableCell>
                    <TableCell>
                      <TextField
                        size="small"
                        type="number"
                        value={row.homework_completion}
                        disabled={absent}
                        onChange={(e) => updateRow(s.id, { homework_completion: e.target.value })}
                        sx={{ width: 80 }}
                      />
                    </TableCell>
                    <TableCell>
                      <TextField
                        size="small"
                        type="number"
                        value={row.homework_accuracy}
                        disabled={absent}
                        onChange={(e) => updateRow(s.id, { homework_accuracy: e.target.value })}
                        sx={{ width: 80 }}
                      />
                    </TableCell>
                    {exams.map((e) => {
                      const cell = row.exams[e.key] ?? emptyCell();
                      return (
                        <TableCell key={e.key} sx={{ whiteSpace: 'nowrap' }}>
                          <Select
                            size="small"
                            value={cell.result}
                            disabled={absent}
                            onChange={(ev) => updateCell(s.id, e.key, { result: ev.target.value as ExamResult })}
                            sx={{ mr: 1 }}
                          >
                            <MenuItem value="scored">{isScoreCategory(e.category) ? '점수' : '등급'}</MenuItem>
                            <MenuItem value="unsubmitted">미제출</MenuItem>
                            <MenuItem value="not_taken">미응시</MenuItem>
                          </Select>
                          {cell.result === 'scored' &&
                            !absent &&
                            (isScoreCategory(e.category) ? (
                              <TextField
                                size="small"
                                type="number"
                                placeholder={`/${e.max_score || '?'}`}
                                value={cell.score}
                                onChange={(ev) => updateCell(s.id, e.key, { score: ev.target.value })}
                                sx={{ width: 80 }}
                              />
                            ) : (
                              <Select
                                size="small"
                                value={cell.grade}
                                onChange={(ev) => updateCell(s.id, e.key, { grade: ev.target.value })}
                              >
                                {GRADES.map((g) => (
                                  <MenuItem key={g} value={g}>
                                    {g}
                                  </MenuItem>
                                ))}
                              </Select>
                            ))}
                        </TableCell>
                      );
                    })}
                    <TableCell>
                      {rowActions[s.id] && (
                        <Typography variant="caption" display="block">
                          {ACTION_LABEL[rowActions[s.id]] ?? rowActions[s.id]}
                        </Typography>
                      )}
                      {(rowErrors[s.id] ?? []).map((m, i) => (
                        <Typography key={i} variant="caption" color="error" display="block">
                          {m}
                        </Typography>
                      ))}
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </TableContainer>

        {error && (
          <Alert severity="error" sx={{ mt: 2 }}>
            {error}
          </Alert>
        )}
        {preview && (
          <Alert severity="success" sx={{ mt: 2 }}>
            저장하면: 출석 {preview.attendance_created}건 생성 · {preview.attendance_updated}건 덮어쓰기 · 기존 기록이 있어
            건너뜀 {preview.skipped_existing}명 · 결석 {preview.absent}명 / 시험 {preview.exams_created}건 생성 ·{' '}
            {preview.exams_updated}건 덮어쓰기 · 미응시 {preview.exams_not_taken}건
          </Alert>
        )}
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose} disabled={busy}>
          취소
        </Button>
        <Button variant="outlined" onClick={() => run(true)} disabled={busy || students.length === 0}>
          미리 확인
        </Button>
        <Button variant="contained" onClick={() => run(false)} disabled={busy || !preview}>
          {busy ? <CircularProgress size={22} /> : '저장'}
        </Button>
      </DialogActions>
    </Dialog>
  );
};

export default BulkRecordDialog;
