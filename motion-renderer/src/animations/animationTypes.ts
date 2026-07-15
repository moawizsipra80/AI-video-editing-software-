import type {CSSProperties} from 'react';
import type {AnimationType} from '../types';

export const stateFor = (type: AnimationType, amount: number): CSSProperties => {
  const distance = 110 * amount;
  switch (type) {
    case 'slide_from_left': return {transform: `translateX(${-distance}%)`};
    case 'slide_from_right': return {transform: `translateX(${distance}%)`};
    case 'slide_from_top': return {transform: `translateY(${-distance}%)`};
    case 'slide_from_bottom': return {transform: `translateY(${distance}%)`};
    case 'slide_to_left': return {transform: `translateX(${-distance}%)`};
    case 'slide_to_right': return {transform: `translateX(${distance}%)`};
    case 'slide_to_top': return {transform: `translateY(${-distance}%)`};
    case 'slide_to_bottom': return {transform: `translateY(${distance}%)`};
    case 'scale_in': return {transform: `scale(${1 - 0.35 * amount})`};
    case 'scale_out': return {transform: `scale(${1 + 0.35 * amount})`};
    case 'fade_in': case 'fade_out': return {opacity: 1 - amount};
    default: return {};
  }
};
