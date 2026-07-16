import type {CSSProperties} from 'react';
import {Easing, interpolate} from 'remotion';
import type {ElementAnimation} from '../types';
import {stateFor} from './animationTypes';

export const enterHoldExitStyle = (frame: number, fps: number, animation: ElementAnimation): CSSProperties => {
  const delay = (animation.enter.delay ?? 0) * fps;
  const enterEnd = delay + animation.enter.duration * fps;
  const holdEnd = enterEnd + animation.hold.duration * fps;
  const exitEnd = holdEnd + animation.exit.duration * fps;
  if (frame < enterEnd) {
    const amount = interpolate(frame, [delay, enterEnd], [1, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.out(Easing.cubic)});
    return stateFor(animation.enter.type, amount);
  }
  if (frame <= holdEnd) return {};
  const amount = interpolate(frame, [holdEnd, exitEnd], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.inOut(Easing.cubic)});
  return stateFor(animation.exit.type, amount);
};
