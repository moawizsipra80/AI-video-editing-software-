import React from 'react';
import {AbsoluteFill, interpolate, OffthreadVideo, Sequence, staticFile, useCurrentFrame, useVideoConfig} from 'remotion';
import type {EditPlan, GraphicsScene} from './types';
import {Mosaic4} from './templates/Mosaic4'; import {Mosaic6} from './templates/Mosaic6'; import {SplitScreen3} from './templates/SplitScreen3'; import {HeadlineCard} from './templates/HeadlineCard';

const Scene: React.FC<{scene:GraphicsScene}> = ({scene}) => <AbsoluteFill style={{backgroundColor:'#050812'}}>
  {scene.layout==='mosaic_4'&&<Mosaic4 assets={scene.assets}/>} {scene.layout==='mosaic_6'&&<Mosaic6 assets={scene.assets}/>} {scene.layout==='split_3'&&<SplitScreen3 assets={scene.assets}/>} <HeadlineCard text={scene.headline} animation={scene.headline_animation}/>
</AbsoluteFill>;
const TransitionedScene:React.FC<{scene:GraphicsScene}>=({scene})=>{const frame=useCurrentFrame();const {fps}=useVideoConfig();const total=Math.round(scene.duration*fps);const edge=Math.max(1,Math.round(.35*fps));const opacity=interpolate(frame,[0,edge,total-edge,total],[0,1,1,0],{extrapolateLeft:'clamp',extrapolateRight:'clamp'});return <AbsoluteFill style={{opacity}}><Scene scene={scene}/></AbsoluteFill>};
export const VideoComposition: React.FC<EditPlan> = (plan) => <AbsoluteFill style={{backgroundColor:'black'}}>
  <OffthreadVideo src={staticFile(plan.source_video_path)} style={{width:'100%',height:'100%',objectFit:'cover'}} muted={!plan.audio_plan.preserve_source_audio}/>
  {plan.graphics_scenes.map(s=><Sequence key={s.id} from={Math.round(s.start_time*plan.fps)} durationInFrames={Math.round(s.duration*plan.fps)}><TransitionedScene scene={s}/></Sequence>)}
</AbsoluteFill>;
