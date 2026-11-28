import React from 'react';
import { Box } from '@mui/material';

/** 알림톡으로 실제로 나갈 문자를 그대로 보여준다 (서버가 만든 문자). */
const MessagePreview: React.FC<{ text?: string }> = ({ text }) => (
  <Box
    component="pre"
    sx={{
      m: 0,
      p: 1.5,
      whiteSpace: 'pre-wrap',
      wordBreak: 'break-word',
      fontFamily: 'inherit',
      fontSize: '0.875rem',
      lineHeight: 1.6,
      backgroundColor: '#fafafa',
      border: '1px solid #eee',
      borderRadius: 1,
    }}
  >
    {text || '(미리보기 없음)'}
  </Box>
);

export default MessagePreview;
