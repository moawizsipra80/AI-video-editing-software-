import React from 'react'; import type {MotionAsset} from '../types'; import {MotionGrid} from './MotionGrid';
export const Mosaic6: React.FC<{assets:MotionAsset[]}> = ({assets}) => <MotionGrid assets={assets.slice(0,6)} columns={3}/>;
