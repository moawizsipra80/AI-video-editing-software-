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
    case 'zoom_in': return {transform: `scale(${1 - 0.65 * amount})`, opacity: 1 - amount * 0.35};
    case 'zoom_out': return {transform: `scale(${1 + 0.55 * amount})`, opacity: 1 - amount};
    case 'rotate_in': return {transform: `rotate(${-18 * amount}deg) scale(${1 - 0.28 * amount})`, opacity: 1 - amount * 0.5};
    case 'rotate_out': return {transform: `rotate(${16 * amount}deg) scale(${1 - 0.2 * amount})`, opacity: 1 - amount};
    case 'drop_bounce': return {transform: `translateY(${-85 * amount}%) rotate(${3 * amount}deg)`, opacity: 1 - amount * 0.45};
    case 'flip_in': return {transform: `perspective(900px) rotateY(${85 * amount}deg)`, opacity: 1 - amount * 0.6};
    case 'flip_out': return {transform: `perspective(900px) rotateY(${-85 * amount}deg)`, opacity: 1 - amount};
    case 'pop_in': return {transform: `scale(${1 - 0.22 * amount}) translateY(${12 * amount}%)`, opacity: 1 - amount};
    case 'blur_in': return {filter: `blur(${12 * amount}px)`, transform: `scale(${1 + 0.08 * amount})`, opacity: 1 - amount};
    case 'blur_out': return {filter: `blur(${12 * amount}px)`, transform: `scale(${1 - 0.08 * amount})`, opacity: 1 - amount};
    case 'fade_in': case 'fade_out': return {opacity: 1 - amount};
    default: return {};
  }
};
