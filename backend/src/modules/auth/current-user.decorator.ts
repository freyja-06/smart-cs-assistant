import { createParamDecorator, ExecutionContext } from '@nestjs/common';
import { JwtUser } from './auth.types.js';

export const CurrentUser = createParamDecorator(
  (data: unknown, ctx: ExecutionContext): JwtUser | undefined => {
    const request = ctx.switchToHttp().getRequest();
    return request.user as JwtUser;
  },
);
