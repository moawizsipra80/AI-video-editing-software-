import React from 'react'; import type {MotionAsset} from '../types'; import {MotionGrid} from './MotionGrid';
export const Mosaic4: React.FC<{assets:MotionAsset[]}> = ({assets}) => <MotionGrid assets={assets.slice(0,4)} columns={2}/>;
