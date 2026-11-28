import { businessDateString } from './dateUtils';

// 새벽 4시 전에는 전날로 본다 (수업 끝나고 자정을 넘겨 입력·전송하는 경우)
describe('businessDateString', () => {
  const at = (y: number, m: number, d: number, h: number, min = 0) => new Date(y, m - 1, d, h, min);

  it('낮에는 그날', () => {
    expect(businessDateString(at(2026, 11, 28, 15))).toBe('2026-11-28');
  });

  it('자정 넘어 새벽 3시 59분까지는 전날', () => {
    expect(businessDateString(at(2026, 11, 29, 0, 30))).toBe('2026-11-28');
    expect(businessDateString(at(2026, 11, 29, 3, 59))).toBe('2026-11-28');
  });

  it('새벽 4시부터는 그날', () => {
    expect(businessDateString(at(2026, 11, 29, 4, 0))).toBe('2026-11-29');
  });

  it('달·해가 바뀌는 날도 전날로', () => {
    expect(businessDateString(at(2026, 12, 1, 1))).toBe('2026-11-30');
    expect(businessDateString(at(2027, 1, 1, 2))).toBe('2026-12-31');
  });
});
