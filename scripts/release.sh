#!/usr/bin/env bash
# ECS services/task definitions already contain the networks, roles, health checks
# and runtime secret references. Change just the intended image.
set -euo pipefail
: "${ECS_CLUSTER:?set ECS_CLUSTER}" "${AWS_REGION:?set AWS_REGION}" "${GITHUB_SHA:?missing revision}"
account=$(aws sts get-caller-identity --query Account --output text)
registry="$account.dkr.ecr.$AWS_REGION.amazonaws.com"
aws ecr get-login-password | docker login --username AWS --password-stdin "$registry"
trap 'docker logout "$registry" >/dev/null' EXIT
declare -A refs
for image in yugma-backend yugma-web; do
  tag="$registry/$image:$GITHUB_SHA"
  docker tag "$image" "$tag"
  docker push "$tag"
  digest=$(aws ecr describe-images --repository-name "$image" --image-ids imageTag="$GITHUB_SHA" --query 'imageDetails[0].imageDigest' --output text)
  [[ "$digest" =~ ^sha256:[a-f0-9]{64}$ ]]
  refs[$image]="$registry/$image@$digest"
done
for service in yugma-mcp yugma-api yugma-web; do
  image=yugma-backend
  if [[ "$service" == yugma-web ]]; then image=yugma-web; fi
  task=$(aws ecs describe-services --cluster "$ECS_CLUSTER" --services "$service" --query 'services[0].taskDefinition' --output text)
  aws ecs describe-task-definition --task-definition "$task" --query taskDefinition --output json |
    jq -e --arg name "$service" --arg image "${refs[$image]}" '
      select(any(.containerDefinitions[]; .name == $name))
      | (.containerDefinitions[] | select(.name == $name) | .image) = $image
      | del(.taskDefinitionArn,.revision,.status,.requiresAttributes,.compatibilities,.registeredAt,.registeredBy)' > "$RUNNER_TEMP/task.json"
  new=$(aws ecs register-task-definition --cli-input-json "file://$RUNNER_TEMP/task.json" --query taskDefinition.taskDefinitionArn --output text)
  aws ecs update-service --cluster "$ECS_CLUSTER" --service "$service" --task-definition "$new" --query service.serviceName
  aws ecs wait services-stable --cluster "$ECS_CLUSTER" --services "$service"
  active=$(aws ecs describe-services --cluster "$ECS_CLUSTER" --services "$service" --query 'services[0].taskDefinition' --output text)
  [[ "$active" == "$new" ]]
done
