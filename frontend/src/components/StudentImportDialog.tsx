import React, { useState } from 'react';
import {
  Alert,
  Box,
  Button,
  Chip,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Typography,
} from '@mui/material';
import DownloadIcon from '@mui/icons-material/Download';
import UploadFileIcon from '@mui/icons-material/UploadFile';
import { studentAPI } from '../services/api';

interface ImportRow {
  row: number;
  name: string;
  school: string;
  parent_phone: string;
  classes: string[];
  status: 'create' | 'update' | 'skip' | 'error';
  messages: string[];
}

interface ImportResult {
  summary: { total: number; create: number; update: number; skip: number; error: number };
  rows: ImportRow[];
  committed: boolean;
  saved?: { created: number; updated: number };
}

const STATUS_LABEL: Record<ImportRow['status'], { label: string; color: 'success' | 'info' | 'default' | 'error' }> = {
  create: { label: '새로 등록', color: 'success' },
  update: { label: '반 추가', color: 'info' },
  skip: { label: '건너뜀', color: 'default' },
  error: { label: '오류', color: 'error' },
};

interface Props {
  open: boolean;
  onClose: () => void;
  onImported: (message: string) => void;
}

/**
 * 학생 엑셀 일괄 등록
 * 1) 양식 내려받기 → 2) 채운 파일 업로드 → 미리보기(행별 상태) → 3) 등록
 */
const StudentImportDialog: React.FC<Props> = ({ open, onClose, onImported }) => {
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<ImportResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const reset = () => {
    setFile(null);
    setResult(null);
    setError('');
  };

  const handleClose = () => {
    if (busy) return;
    reset();
    onClose();
  };

  const handleDownload = async () => {
    try {
      setError('');
      await studentAPI.downloadImportTemplate();
    } catch (err: any) {
      setError(err.message || '양식을 내려받지 못했습니다.');
    }
  };

  const handleFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const selected = e.target.files?.[0] ?? null;
    e.target.value = '';
    if (!selected) return;
    setFile(selected);
    setResult(null);
    setError('');
    try {
      setBusy(true);
      setResult(await studentAPI.importStudents(selected, false));
    } catch (err: any) {
      setError(err.message || '파일을 읽지 못했습니다.');
    } finally {
      setBusy(false);
    }
  };

  const handleCommit = async () => {
    if (!file) return;
    try {
      setBusy(true);
      setError('');
      const saved: ImportResult = await studentAPI.importStudents(file, true);
      const { created = 0, updated = 0 } = saved.saved ?? {};
      const skipped = saved.summary.skip + saved.summary.error;
      onImported(
        `학생 ${created}명을 새로 등록하고 ${updated}명에게 반을 추가했습니다.` +
          (skipped ? ` (${skipped}행은 건너뜀)` : '')
      );
      reset();
      onClose();
    } catch (err: any) {
      setError(err.message || '등록 중 오류가 발생했습니다.');
      if (err.data?.rows) setResult(err.data as ImportResult);
    } finally {
      setBusy(false);
    }
  };

  const toSave = result ? result.summary.create + result.summary.update : 0;

  return (
    <Dialog open={open} onClose={handleClose} maxWidth="lg" fullWidth>
      <DialogTitle>엑셀로 학생 일괄 등록</DialogTitle>
      <DialogContent>
        <Alert severity="info" sx={{ mb: 2 }}>
          <Box component="ol" sx={{ m: 0, pl: 2.5, '& li': { typography: 'body2' }, '& li + li': { mt: 0.25 } }}>
            <li>
              <b>양식 내려받기</b> → 이름·학교·학부모 연락처·수강반(목록에서 선택)을 채워요
            </li>
            <li>
              <b>채운 파일 업로드</b> → 미리보기가 나와요
            </li>
            <li>
              확인하고 <b>등록</b>을 누르세요
            </li>
          </Box>
          <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 0.75 }}>
            이미 있는 학생(이름과 학부모 연락처가 같음)은 새로 만들지 않고 반만 추가해요.
          </Typography>
        </Alert>

        <Box sx={{ display: 'flex', gap: 1, mb: 2, flexWrap: 'wrap' }}>
          <Button variant="outlined" startIcon={<DownloadIcon />} onClick={handleDownload} disabled={busy}>
            양식 내려받기
          </Button>
          <Button variant="contained" component="label" startIcon={<UploadFileIcon />} disabled={busy}>
            채운 파일 업로드
            <input hidden type="file" accept=".xlsx" onChange={handleFile} />
          </Button>
          {file && (
            <Typography variant="body2" sx={{ alignSelf: 'center' }}>
              {file.name}
            </Typography>
          )}
          {busy && <CircularProgress size={24} sx={{ alignSelf: 'center' }} />}
        </Box>

        {error && (
          <Alert severity="error" sx={{ mb: 2 }}>
            {error}
          </Alert>
        )}

        {result && (
          <>
            <Box sx={{ display: 'flex', gap: 1, mb: 1, flexWrap: 'wrap' }}>
              <Chip label={`전체 ${result.summary.total}행`} />
              <Chip color="success" label={`새로 등록 ${result.summary.create}`} />
              <Chip color="info" label={`반 추가 ${result.summary.update}`} />
              <Chip label={`건너뜀 ${result.summary.skip}`} />
              <Chip color="error" label={`오류 ${result.summary.error}`} />
            </Box>
            {result.summary.error > 0 && (
              <Alert severity="warning" sx={{ mb: 1 }}>
                오류가 있는 행은 등록되지 않습니다. 엑셀을 고쳐 다시 올리거나, 나머지만 먼저 등록할 수 있습니다.
              </Alert>
            )}
            <TableContainer sx={{ maxHeight: 420 }}>
              <Table size="small" stickyHeader>
                <TableHead>
                  <TableRow>
                    <TableCell>행</TableCell>
                    <TableCell>상태</TableCell>
                    <TableCell>이름</TableCell>
                    <TableCell>학교</TableCell>
                    <TableCell>학부모 연락처</TableCell>
                    <TableCell>수강반</TableCell>
                    <TableCell>메모</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {result.rows.map((r) => (
                    <TableRow key={r.row} sx={r.status === 'error' ? { backgroundColor: '#fff4f4' } : undefined}>
                      <TableCell>{r.row}</TableCell>
                      <TableCell>
                        <Chip size="small" color={STATUS_LABEL[r.status].color} label={STATUS_LABEL[r.status].label} />
                      </TableCell>
                      <TableCell>{r.name}</TableCell>
                      <TableCell>{r.school}</TableCell>
                      <TableCell sx={{ whiteSpace: 'nowrap' }}>{r.parent_phone}</TableCell>
                      <TableCell>{r.classes.join(', ')}</TableCell>
                      <TableCell>
                        {r.messages.map((m, i) => (
                          <Typography key={i} variant="caption" display="block" color={r.status === 'error' ? 'error' : 'text.secondary'}>
                            {m}
                          </Typography>
                        ))}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TableContainer>
          </>
        )}
      </DialogContent>
      <DialogActions>
        <Button onClick={handleClose} disabled={busy}>
          취소
        </Button>
        <Button variant="contained" onClick={handleCommit} disabled={busy || !result || toSave === 0}>
          {toSave > 0 ? `${toSave}명 등록` : '등록'}
        </Button>
      </DialogActions>
    </Dialog>
  );
};

export default StudentImportDialog;
