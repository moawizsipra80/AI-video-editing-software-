import React from 'react'; import type {MotionAsset} from '../types'; import {MotionGrid} from './MotionGrid';
export const SplitScreen3: React.FC<{assets:MotionAsset[]}> = ({assets}) => <MotionGrid assets={assets.slice(0,3)} columns={3}/>;
