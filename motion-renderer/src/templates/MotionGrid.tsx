import React from 'react';
import {Img, OffthreadVideo, staticFile, useCurrentFrame, useVideoConfig} from 'remotion';
import type {MotionAsset} from '../types';
import {enterHoldExitStyle} from '../animations/enterExit';

export const MotionGrid: React.FC<{assets: MotionAsset[]; columns: number}> = ({assets, columns}) => {
  const frame = useCurrentFrame(); const {fps} = useVideoConfig();
  return <div style={{display:'grid', gridTemplateColumns:`repeat(${columns},1fr)`, gap:12, width:'100%', height:'100%', padding:24, boxSizing:'border-box'}}>
    {assets.map((asset) => <div key={asset.tile_index} style={{overflow:'hidden', borderRadius:18, ...enterHoldExitStyle(frame,fps,asset.animation)}}>
      {asset.asset_type === 'image' ? <Img src={staticFile(asset.asset_path)} style={mediaStyle}/> : <OffthreadVideo muted src={staticFile(asset.asset_path)} style={mediaStyle}/>} 
    </div>)}
  </div>;
};
const mediaStyle: React.CSSProperties = {width:'100%',height:'100%',objectFit:'cover'};
