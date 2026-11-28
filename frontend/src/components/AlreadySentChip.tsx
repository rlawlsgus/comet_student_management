import React from 'react';
import { Chip, Tooltip } from '@mui/material';

export interface AlreadySentInfo {
  sent_at: string;
  status: 'SUCCESS' | 'UNKNOWN';
  log_id: number;
}

const formatTime = (iso: string) => {
  const d = new Date(iso);
  const pad = (n: number) => n.toString().padStart(2, '0');
  return `${d.getMonth() + 1}/${d.getDate()} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
};

/** 알림톡 미리보기에서 "같은 내용으로 이미 보냄" 표시 */
const AlreadySentChip: React.FC<{ info?: AlreadySentInfo | null }> = ({ info }) => {
  if (!info) return null;
  const known = info.status === 'SUCCESS';
  return (
    <Tooltip
      title={
        known
          ? '같은 내용으로 이미 보냈습니다. 다시 보내려면 "이미 보낸 학생에게도 다시 보내기"를 체크하세요.'
          : '같은 내용으로 보냈지만 결과를 알 수 없습니다(전달됐을 수 있음). 발송 이력을 확인하세요.'
      }
    >
      <Chip
        size="small"
        color={known ? 'success' : 'warning'}
        variant="outlined"
        label={`${known ? '이미 발송' : '발송 결과 불명'} ${formatTime(info.sent_at)}`}
        sx={{ ml: 1 }}
      />
    </Tooltip>
  );
};

export default AlreadySentChip;
