export type AnimationType = 'none' | 'slide_from_left' | 'slide_from_right' | 'slide_from_top' |
  'slide_from_bottom' | 'slide_to_left' | 'slide_to_right' | 'slide_to_top' |
  'slide_to_bottom' | 'scale_in' | 'scale_out' | 'fade_in' | 'fade_out' |
  'rotate_in' | 'rotate_out' | 'zoom_in' | 'zoom_out' | 'drop_bounce' |
  'flip_in' | 'flip_out' | 'pop_in' | 'blur_in' | 'blur_out';
export interface AnimationPhase {type: AnimationType; duration: number; delay?: number}
export interface ElementAnimation {enter: AnimationPhase; hold: AnimationPhase; exit: AnimationPhase; loop: false}
export interface MotionAsset {asset_path: string; asset_type: 'video' | 'image'; tile_index: number; relevance_score?: number | null; animation: ElementAnimation}
export interface GraphicsScene {id: string; type: string; start_time: number; duration: number; layout: 'mosaic_4'|'mosaic_6'|'split_3'|'headline_card'; headline: string; assets: MotionAsset[]; headline_animation: ElementAnimation}
export interface BrollScene {asset_path: string; start_time: number; duration: number; fade_in_duration?: number; fade_out_duration?: number}
export interface CaptionScene {text: string; start_time: number; end_time: number}
export interface AudioPlan {preserve_source_audio: boolean}
export interface TransitionScene {type: string; start_time: number; duration: number}
export interface OutputSettings {target_format: string; width: number; height: number; codec: string; pixel_format: string}
export interface EditPlan extends Record<string, unknown> {source_video_path: string; duration: number; fps: number; width: number; height: number; protected_intro_seconds: number; graphics_scenes: GraphicsScene[]; broll_scenes: BrollScene[]; captions: CaptionScene[]; audio_plan: AudioPlan; transitions: TransitionScene[]; output_settings: OutputSettings}
