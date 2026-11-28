/**
 * 시간 문자열을 HH:MM 형식으로 변환
 * @param timeString - "14:00:00" 형식의 시간 문자열
 * @returns "14:00" 형식의 시간 문자열
 */
export const formatTime = (timeString: string | null | undefined): string => {
  if (!timeString) return '-';
  try {
    // "14:00:00" 형식을 "14:00" 형식으로 변환
    const time = new Date(`2000-01-01T${timeString}`);
    return time.toLocaleTimeString("ko-KR", {
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    });
  } catch (error) {
    // 파싱 실패 시 원본 문자열 반환
    return timeString;
  }
};

/**
 * 날짜를 YYYY-MM-DD 형식으로 변환
 * @param date - Date 객체 또는 날짜 문자열
 * @returns "2024-01-01" 형식의 날짜 문자열
 */
export const formatDate = (date: Date | string): string => {
  try {
    const dateObj = typeof date === "string" ? new Date(date) : date;
    return dateObj.toISOString().split("T")[0];
  } catch (error) {
    return String(date);
  }
};

/**
 * 날짜를 한국어 형식으로 변환
 * @param date - Date 객체 또는 날짜 문자열
 * @returns "2024년 1월 1일" 형식의 날짜 문자열
 */
export const formatDateKorean = (date: Date | string): string => {
  try {
    const dateObj = typeof date === "string" ? new Date(date) : date;
    return dateObj.toLocaleDateString("ko-KR", {
      year: "numeric",
      month: "long",
      day: "numeric",
    });
  } catch (error) {
    return String(date);
  }
};

/**
 * 하루가 시작되는 시각. 이 시각 전(자정~새벽 3시 59분)은 '전날'로 본다.
 * 수업이 끝나고 자정을 넘겨 출석 입력·알림톡 전송을 하는 경우를 위해.
 * (조교 관리 사이트의 근무 입력도 같은 규칙: 0~4시면 전날)
 */
export const BUSINESS_DAY_START_HOUR = 4;

/** 지금 기준 '업무 날짜'. 새벽 4시 전이면 전날 (시각은 그대로 유지) */
export const businessDate = (now: Date = new Date()): Date => {
  const d = new Date(now);
  if (d.getHours() < BUSINESS_DAY_START_HOUR) d.setDate(d.getDate() - 1);
  return d;
};

/** businessDate() 를 "2024-01-31" 형식으로 (브라우저 현지 시간 기준) */
export const businessDateString = (now: Date = new Date()): string => {
  const d = businessDate(now);
  const pad = (n: number) => n.toString().padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
};
